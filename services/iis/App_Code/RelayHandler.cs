using System;
using System.Data;
using System.Data.SqlClient;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Web;
using System.Web.Script.Serialization;

/// <summary>Serve bounded synthetic read/write work through IIS with a fixed SQL pool.</summary>
public sealed class RelayHandler : HttpTaskAsyncHandler
{
    private static readonly System.Collections.Generic.IReadOnlyDictionary<string, string> Runtime = ReadEnvironment();
    private static readonly string Role = ReadRole();
    private static readonly string Server = Runtime["SQL_SERVER"];
    private static readonly string Password = Runtime["SQL_PASSWORD"];
    private static readonly int PoolSize = ReadPoolSize();
    private static readonly int WorkerProcesses = ReadRuntimeInteger("IIS_WORKER_PROCESSES_EFFECTIVE", 1);
    private static readonly int PodConnectionBudget = ReadRuntimeInteger("IIS_SQL_POD_CONNECTION_BUDGET", PoolSize);
    private static readonly int CpuLimitMillicores = ReadRuntimeInteger("IIS_CPU_LIMIT_MILLICORES", Environment.ProcessorCount * 1000);
    private static readonly bool RuntimeConfigured = !String.IsNullOrEmpty(Runtime["IIS_WORKER_PROCESSES_EFFECTIVE"])
        && !String.IsNullOrEmpty(Runtime["IIS_SQL_POD_CONNECTION_BUDGET"]);
    private static readonly int ProcessId = ReadProcessId();
    private static readonly SemaphoreSlim Admission = new SemaphoreSlim(PoolSize, PoolSize);
    private static long completed, failed, inflight, elapsedTicks;
    private static int lastSqlErrorNumber, lastSqlErrorClass, lastSqlErrorState;

    /// <summary>Allow handler reuse; all request-owned state stays local.</summary>
    public override bool IsReusable { get { return true; } }

    /// <summary>Resolve the owned environment inputs once before request handling.</summary>
    /// <returns>A private read-only snapshot, including missing values.</returns>
    private static System.Collections.Generic.IReadOnlyDictionary<string, string> ReadEnvironment()
    {
        var values = new System.Collections.Generic.Dictionary<string, string>();
        foreach (string name in new[] { "OUTSYSTEMS_ROLE", "SQL_SERVER", "SQL_PASSWORD", "SQL_MAX_POOL_SIZE",
            "IIS_WORKER_PROCESSES_EFFECTIVE", "IIS_SQL_POD_CONNECTION_BUDGET", "IIS_CPU_LIMIT_MILLICORES" })
            values[name] = Environment.GetEnvironmentVariable(name);
        return new System.Collections.ObjectModel.ReadOnlyDictionary<string, string>(values);
    }

    /// <summary>Validate one numeric runtime observation without reading the environment again.</summary>
    /// <param name="name">Owned snapshot field.</param>
    /// <param name="fallback">Legacy single-process default.</param>
    /// <returns>A positive configured integer.</returns>
    private static int ReadRuntimeInteger(string name, int fallback)
    {
        if (String.IsNullOrEmpty(Runtime[name])) return fallback;
        int value;
        if (!Int32.TryParse(Runtime[name], out value) || value < 1)
            throw new InvalidOperationException("An IIS runtime budget is invalid.");
        return value;
    }

    /// <summary>Read the owned worker identity and release its process handle.</summary>
    /// <returns>The current IIS worker process identifier.</returns>
    private static int ReadProcessId()
    {
        using (var process = Process.GetCurrentProcess()) return process.Id;
    }

    /// <summary>Expose local process capacity independently of SQL readiness.</summary>
    /// <param name="context">Owned HTTP response.</param>
    private static void WriteStatus(HttpContext context)
    {
        int workerSlots, ioSlots, maxWorkerSlots, maxIoSlots;
        ThreadPool.GetAvailableThreads(out workerSlots, out ioSlots);
        ThreadPool.GetMaxThreads(out maxWorkerSlots, out maxIoSlots);
        using (var process = Process.GetCurrentProcess())
            context.Response.Write(new JavaScriptSerializer().Serialize(new {
                runtimeConfigured = RuntimeConfigured, sqlConfigured = !String.IsNullOrEmpty(Server) && !String.IsNullOrEmpty(Password),
                lastSqlErrorNumber = Volatile.Read(ref lastSqlErrorNumber), lastSqlErrorClass = Volatile.Read(ref lastSqlErrorClass),
                lastSqlErrorState = Volatile.Read(ref lastSqlErrorState),
                processId = ProcessId, workerProcesses = WorkerProcesses, sqlPoolPerProcess = PoolSize,
                sqlPodConnectionBudget = PodConnectionBudget, configuredCpuMillicores = CpuLimitMillicores,
                clrReportedProcessors = Environment.ProcessorCount, processThreads = process.Threads.Count,
                cpuSeconds = process.TotalProcessorTime.TotalSeconds, workingSetBytes = process.WorkingSet64,
                privateMemoryBytes = process.PrivateMemorySize64, availableWorkerThreadSlots = workerSlots,
                maximumWorkerThreadSlots = maxWorkerSlots, availableIoThreadSlots = ioSlots, maximumIoThreadSlots = maxIoSlots
            }));
    }

    /// <summary>Restrict the runtime role to the two owned routing responsibilities.</summary>
    private static string ReadRole()
    {
        string role = Runtime["OUTSYSTEMS_ROLE"] ?? "read";
        if (role != "read" && role != "write") throw new InvalidOperationException("OUTSYSTEMS_ROLE requires read or write.");
        return role;
    }

    /// <summary>Validate the pool ceiling once at application startup.</summary>
    private static int ReadPoolSize()
    {
        int size;
        if (!Int32.TryParse(Runtime["SQL_MAX_POOL_SIZE"] ?? "8", out size) || size < 1 || size > 64)
            throw new InvalidOperationException("SQL_MAX_POOL_SIZE requires an integer from 1 through 64.");
        return size;
    }

    /// <summary>Read a fixed repository-owned query, independently of request input.</summary>
    private static string Query(string name)
    {
        return File.ReadAllText(Path.Combine(HttpRuntime.AppDomainAppPath, "Queries", name + ".sql"));
    }

    /// <summary>Build the role-specific, bounded, encrypted outsystems connection contract.</summary>
    private static SqlConnection Connection()
    {
        if (String.IsNullOrEmpty(Server) || String.IsNullOrEmpty(Password) || (Role != "read" && Role != "write"))
            throw new InvalidOperationException("The SQL runtime configuration is incomplete.");
        var settings = new SqlConnectionStringBuilder {
            DataSource = Server, InitialCatalog = "outsystems", UserID = "relay_" + Role,
            Password = Password, Encrypt = true, TrustServerCertificate = true,
            ConnectTimeout = 3, MaxPoolSize = PoolSize, ApplicationName = "relay-" + Role
        };
        return new SqlConnection(settings.ConnectionString);
    }

    /// <summary>Process only the fixed health, metric and role-specific API routes.</summary>
    /// <param name="context">IIS-owned HTTP request and response.</param>
    /// <returns>Completion after releasing SQL and admission resources.</returns>
    public override async Task ProcessRequestAsync(HttpContext context)
    {
        var clock = Stopwatch.StartNew();
        Interlocked.Increment(ref inflight);
        context.Response.ContentType = "application/json";
        string path = context.Request.Path;
        try
        {
            if (path == "/healthz") { context.Response.Write("{\"status\":\"live\"}"); return; }
            if (path == "/status") { WriteStatus(context); return; }
            // HTTP.sys can accept traffic while the container entrypoint is still configuring WAS.
            if (!RuntimeConfigured) { context.Response.StatusCode = 503; context.Response.Write("{\"status\":\"starting\"}"); return; }
            if (path == "/startupz") { context.Response.Write("{\"status\":\"configured\"}"); return; }
            if (path == "/metrics")
            {
                context.Response.ContentType = "text/plain; version=0.0.4";
                string labels = "{process_id=\"" + ProcessId.ToString(CultureInfo.InvariantCulture) + "\"}";
                context.Response.Write("relay_requests_total" + labels + " " + Interlocked.Read(ref completed) + "\n"
                    + "relay_failures_total" + labels + " " + Interlocked.Read(ref failed) + "\n"
                    + "relay_inflight" + labels + " " + Math.Max(0, Interlocked.Read(ref inflight) - 1) + "\n"
                    + "relay_request_seconds_sum" + labels + " " + (Interlocked.Read(ref elapsedTicks) / (double)Stopwatch.Frequency).ToString("R", CultureInfo.InvariantCulture) + "\n");
                context.Response.Write("relay_worker_processes_configured " + WorkerProcesses + "\n"
                    + "relay_sql_pool_limit " + PoolSize + "\n"
                    + "relay_sql_pod_connection_budget " + PodConnectionBudget + "\n"
                    + "relay_cpu_limit_millicores " + CpuLimitMillicores + "\n");
                return;
            }
            bool ready = path == "/readyz";
            bool read = path == "/demo/read/items" && context.Request.HttpMethod == "GET" && Role == "read";
            bool write = path == "/demo/write/orders" && context.Request.HttpMethod == "POST" && Role == "write";
            if (!ready && !read && !write) { context.Response.StatusCode = 404; return; }
            if (!await Admission.WaitAsync(100)) { context.Response.StatusCode = 429; return; }
            try
            {
                using (var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5)))
                using (var connection = Connection())
                {
                    await connection.OpenAsync(timeout.Token);
                    using (var command = new SqlCommand(Query(ready ? "ready" : read ? "items" : "order"), connection))
                    {
                        command.CommandTimeout = 3;
                        if (write)
                        {
                            if (context.Request.ContentLength > 8192) { context.Response.StatusCode = 413; return; }
                            string body;
                            using (var stream = new StreamReader(context.Request.InputStream))
                            {
                                var buffer = new char[8193];
                                int length = await stream.ReadBlockAsync(buffer, 0, buffer.Length);
                                if (length > 8192) { context.Response.StatusCode = 413; return; }
                                body = new string(buffer, 0, length);
                            }
                            Order request;
                            try { request = new JavaScriptSerializer().Deserialize<Order>(body); }
                            catch (ArgumentException) { context.Response.StatusCode = 400; return; }
                            Guid id;
                            if (request == null || !Guid.TryParse(request.requestId, out id)
                                || (request.itemId != "airwave" && request.itemId != "link" && request.itemId != "field"))
                            { context.Response.StatusCode = 400; return; }
                            command.Parameters.Add("@request", SqlDbType.UniqueIdentifier).Value = id;
                            command.Parameters.Add("@item", SqlDbType.NVarChar, 32).Value = request.itemId;
                        }
                        if (read)
                        {
                            var rows = new System.Collections.Generic.List<object>();
                            using (var reader = await command.ExecuteReaderAsync(timeout.Token))
                                while (await reader.ReadAsync(timeout.Token))
                                    rows.Add(new { id = reader.GetString(0), stock = reader.GetInt32(1) });
                            context.Response.Write(new JavaScriptSerializer().Serialize(rows));
                        }
                        else
                        {
                            var result = await command.ExecuteScalarAsync(timeout.Token);
                            context.Response.Write(new JavaScriptSerializer().Serialize(new { stock = Convert.ToInt32(result) }));
                        }
                    }
                }
            }
            finally { Admission.Release(); }
        }
        catch (SqlException error)
        {
            // Keep dependency diagnostics numeric; credentials, endpoints and database messages stay private.
            Interlocked.Exchange(ref lastSqlErrorNumber, error.Number);
            Interlocked.Exchange(ref lastSqlErrorClass, (int)error.Class);
            Interlocked.Exchange(ref lastSqlErrorState, (int)error.State);
            Interlocked.Increment(ref failed);
            context.Response.StatusCode = error.Number == 50001 || error.Number == 50002 ? 409 : 503;
            context.Response.Write("{\"error\":\"work-unavailable\"}");
        }
        catch (OperationCanceledException) { Interlocked.Increment(ref failed); context.Response.StatusCode = 503; }
        catch (InvalidOperationException) { Interlocked.Increment(ref failed); context.Response.StatusCode = 503; }
        finally
        {
            Interlocked.Decrement(ref inflight);
            Interlocked.Increment(ref completed);
            Interlocked.Add(ref elapsedTicks, clock.ElapsedTicks);
            Trace.TraceInformation("Relay work finished: role={0} status={1}", Role, context.Response.StatusCode);
        }
    }

    /// <summary>Describe the bounded, idempotent synthetic write request.</summary>
    public sealed class Order
    {
        public string requestId { get; set; }
        public string itemId { get; set; }
    }
}
