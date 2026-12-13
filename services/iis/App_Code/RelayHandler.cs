using System;
using System.Data;
using System.Data.SqlClient;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Web;
using System.Web.Hosting;
using System.Web.Script.Serialization;

/// <summary>Serve bounded synthetic read/write work through IIS with a fixed SQL pool.</summary>
public sealed class RelayHandler : HttpTaskAsyncHandler
{
    private static readonly System.Collections.Generic.IReadOnlyDictionary<string, string> Runtime = ReadEnvironment();
    private static readonly string Role = ReadRole();
    private static readonly string Server = Runtime["SQL_SERVER"];
    private static readonly string Password = Runtime["SQL_PASSWORD"];
    private static readonly int PoolSize = ReadPoolSize();
    private static readonly int WorkerProcesses = ReadRuntimeInteger(
        "IIS_WORKER_PROCESSES_EFFECTIVE",
        1
    );
    private static readonly int PodConnectionBudget = ReadRuntimeInteger(
        "IIS_SQL_POD_CONNECTION_BUDGET",
        PoolSize
    );
    private static readonly int CpuLimitMillicores = ReadRuntimeInteger(
        "IIS_CPU_LIMIT_MILLICORES",
        Environment.ProcessorCount * 1000
    );
    private static readonly bool RuntimeConfigured = !String.IsNullOrEmpty(Runtime["IIS_WORKER_PROCESSES_EFFECTIVE"])
        && !String.IsNullOrEmpty(Runtime["IIS_SQL_POD_CONNECTION_BUDGET"]);
    private static readonly int ProcessId = ReadProcessId();
    private static readonly IisResourceSampler Resources = new IisResourceSampler(
        CpuLimitMillicores,
        WorkerProcesses,
        ReadRuntimeLong(
            "IIS_MEMORY_LIMIT_BYTES",
            0
        ),
        ReadAdmissionCount(
            "IIS_MEMORY_RESERVE_PERCENT",
            25
        )
    );
    private static readonly AdaptiveAdmission Admission = CreateAdmission();
    private static readonly AdmissionLifecycle Lifecycle = new AdmissionLifecycle(Admission);
    private static long completed, failed, inflight, elapsedTicks;
    private static int lastSqlErrorNumber, lastSqlErrorClass, lastSqlErrorState;

    /// <summary>Allow handler reuse; all request-owned state stays local.</summary>
    public override bool IsReusable { get { return true; } }

    /// <summary>Resolve the owned environment inputs once before request handling.</summary>
    /// <returns>A private read-only snapshot, including missing values.</returns>
    private static System.Collections.Generic.IReadOnlyDictionary<string, string> ReadEnvironment()
    {
        var values = new System.Collections.Generic.Dictionary<string, string>();
        foreach (string name in new[]
        {
            "OUTSYSTEMS_ROLE",
            "SQL_SERVER",
            "SQL_TARGET_ROLE",
            "SQL_PASSWORD",
            "SQL_MAX_POOL_SIZE",
            "IIS_WORKER_PROCESSES_EFFECTIVE",
            "IIS_SQL_POD_CONNECTION_BUDGET",
            "IIS_CPU_LIMIT_MILLICORES",
            "IIS_MEMORY_LIMIT_BYTES",
            "IIS_MEMORY_RESERVE_PERCENT",
            "IIS_ADMISSION_MODE",
            "IIS_ADMISSION_MINIMUM",
            "IIS_ADMISSION_INITIAL",
            "IIS_ADMISSION_MAXIMUM_STEP",
            "IIS_ADMISSION_QUEUE_LIMIT",
            "IIS_ADMISSION_INTERVAL_SECONDS",
            "IIS_ADMISSION_TARGET_MILLISECONDS",
            "IIS_ADMISSION_KP",
            "IIS_ADMISSION_KI",
            "IIS_ADMISSION_KD",
            "IIS_ADMISSION_DEADBAND",
            "IIS_ADMISSION_CPU_CEILING",
            "IIS_ADMISSION_MEMORY_CEILING"
        })
            values[name] = Environment.GetEnvironmentVariable(name);
        return new System.Collections.ObjectModel.ReadOnlyDictionary<string, string>(values);
    }

    /// <summary>Validate one numeric runtime observation without reading the environment again.</summary>
    /// <param name="name">Owned snapshot field.</param>
    /// <param name="fallback">Legacy single-process default.</param>
    /// <returns>A positive configured integer.</returns>
    private static int ReadRuntimeInteger(
        string name,
        int fallback
    )
    {
        if (String.IsNullOrEmpty(Runtime[name])) return fallback;
        int value;
        if (!Int32.TryParse(
            Runtime[name],
            out value
        ) || value < 1)
            throw new InvalidOperationException("An IIS runtime budget is invalid.");
        return value;
    }

    /// <summary>Parse an exact nonnegative count before downstream domain validation.</summary>
    /// <param name="name">Owned snapshot key.</param>
    /// <param name="fallback">Default for a missing input.</param>
    /// <returns>A nonnegative integer with overflow rejected.</returns>
    private static int ReadAdmissionCount(
        string name,
        int fallback
    )
    {
        if (String.IsNullOrEmpty(Runtime[name])) return fallback;
        int result;
        if (!Int32.TryParse(
            Runtime[name],
            out result
        ) || result < 0)
            throw new InvalidOperationException("An admission count is invalid.");
        return result;
    }

    /// <summary>Read a finite floating-point control from the central process snapshot.</summary>
    /// <param name="name">Owned configuration key.</param>
    /// <param name="fallback">Default when the variable is missing.</param>
    /// <returns>The configured number; AdmissionOptions owns domain validation.</returns>
    private static double ReadControl(
        string name,
        double fallback
    )
    {
        string text = Runtime[name];
        if (String.IsNullOrEmpty(text)) return fallback;
        double result;
        if (!Double.TryParse(
            text,
            NumberStyles.Float,
            CultureInfo.InvariantCulture,
            out result
        ))
            throw new InvalidOperationException("An admission control value is invalid.");
        return result;
    }

    /// <summary>Parse a nonnegative, potentially large process resource budget.</summary>
    /// <param name="name">Owned snapshot key.</param>
    /// <param name="fallback">Default for a missing optional observation.</param>
    /// <returns>The validated integer budget.</returns>
    private static long ReadRuntimeLong(
        string name,
        long fallback
    )
    {
        if (String.IsNullOrEmpty(Runtime[name])) return fallback;
        long result;
        if (!Int64.TryParse(
            Runtime[name],
            out result
        ) || result < 0)
            throw new InvalidOperationException("A process resource budget is invalid.");
        return result;
    }

    /// <summary>Compose one bounded application pool from the existing per-worker SQL share.</summary>
    /// <returns>The owned admission pool with explicit monotonic time and resource sampling.</returns>
    private static AdaptiveAdmission CreateAdmission()
    {
        string mode = Runtime["IIS_ADMISSION_MODE"] ?? "pid";
        if (mode != "pid" && mode != "static") throw new InvalidOperationException("IIS_ADMISSION_MODE requires pid or static.");
        int initial = mode == "static" ? PoolSize : Math.Min(
            2,
            PoolSize
        );
        var controls = new AdmissionOptions(
            mode == "pid",
            ReadRuntimeInteger(
                "IIS_ADMISSION_MINIMUM",
                1
            ),
            Math.Min(
                PoolSize,
                ReadRuntimeInteger(
                    "IIS_ADMISSION_INITIAL",
                    initial
                )
            ),
            PoolSize,
            Math.Min(
                PoolSize,
                ReadRuntimeInteger(
                    "IIS_ADMISSION_MAXIMUM_STEP",
                    1
                )
            ),
            ReadAdmissionCount(
                "IIS_ADMISSION_QUEUE_LIMIT",
                128
            ),
            ReadControl(
                "IIS_ADMISSION_INTERVAL_SECONDS",
                1
            ),
            ReadControl(
                "IIS_ADMISSION_TARGET_MILLISECONDS",
                Role == "read" ? 250 : 500
            ),
            ReadControl(
                "IIS_ADMISSION_KP",
                0.8
            ),
            ReadControl(
                "IIS_ADMISSION_KI",
                0.2
            ),
            ReadControl(
                "IIS_ADMISSION_KD",
                0.05
            ),
            ReadControl(
                "IIS_ADMISSION_DEADBAND",
                0.05
            ),
            ReadControl(
                "IIS_ADMISSION_CPU_CEILING",
                0.9
            ),
            ReadControl(
                "IIS_ADMISSION_MEMORY_CEILING",
                0.9
            )
        );
        return new AdaptiveAdmission(
            controls,
            () => Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency,
            Resources.Sample
        );
    }

    /// <summary>Own ASP.NET shutdown admission without creating a background control thread.</summary>
    private sealed class AdmissionLifecycle : IRegisteredObject
    {
        private readonly AdaptiveAdmission admission;
        /// <summary>Register the application pool with the hosting shutdown boundary.</summary>
        /// <param name="owner">Application-owned pool closed when ASP.NET stops this application.</param>
        public AdmissionLifecycle(AdaptiveAdmission owner)
        {
            admission = owner;
            HostingEnvironment.RegisterObject(this);
        }
        /// <summary>Release queued requests; the host drains existing bounded SQL operations.</summary>
        /// <param name="immediate">Host escalation flag; admission closure is idempotent for either mode.</param>
        public void Stop(bool immediate)
        {
            admission.Close();
            HostingEnvironment.UnregisterObject(this);
        }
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
        ThreadPool.GetAvailableThreads(
            out workerSlots,
            out ioSlots
        );
        ThreadPool.GetMaxThreads(
            out maxWorkerSlots,
            out maxIoSlots
        );
        using (var process = Process.GetCurrentProcess())
            context.Response.Write(new JavaScriptSerializer().Serialize(new
            {
                runtimeConfigured = RuntimeConfigured,
                sqlConfigured = !String.IsNullOrEmpty(Server) && !String.IsNullOrEmpty(Password),
                lastSqlErrorNumber = Volatile.Read(ref lastSqlErrorNumber),
                lastSqlErrorClass = Volatile.Read(ref lastSqlErrorClass),
                lastSqlErrorState = Volatile.Read(ref lastSqlErrorState),
                processId = ProcessId,
                workerProcesses = WorkerProcesses,
                sqlPoolPerProcess = PoolSize,
                sqlPodConnectionBudget = PodConnectionBudget,
                configuredCpuMillicores = CpuLimitMillicores,
                clrReportedProcessors = Environment.ProcessorCount,
                processThreads = process.Threads.Count,
                cpuSeconds = process.TotalProcessorTime.TotalSeconds,
                workingSetBytes = process.WorkingSet64,
                privateMemoryBytes = process.PrivateMemorySize64,
                availableWorkerThreadSlots = workerSlots,
                maximumWorkerThreadSlots = maxWorkerSlots,
                availableIoThreadSlots = ioSlots,
                maximumIoThreadSlots = maxIoSlots,
                workerMemoryBudgetBytes = Resources.MemoryBudgetBytes,
                admission = Admission.Snapshot()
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
        if (!Int32.TryParse(
            Runtime["SQL_MAX_POOL_SIZE"] ?? "8",
            out size
        ) || size < 1 || size > 64)
            throw new InvalidOperationException("SQL_MAX_POOL_SIZE requires an integer from 1 through 64.");
        return size;
    }

    /// <summary>Read a fixed repository-owned query, independently of request input.</summary>
    private static string Query(string name)
    {
        return File.ReadAllText(Path.Combine(
            HttpRuntime.AppDomainAppPath,
            "Queries",
            name + ".sql"
        ));
    }

    /// <summary>Build the role-specific, bounded, encrypted outsystems connection contract.</summary>
    private static SqlConnection Connection()
    {
        if (String.IsNullOrEmpty(Server) || String.IsNullOrEmpty(Password) || (Role != "read" && Role != "write"))
            throw new InvalidOperationException("The SQL runtime configuration is incomplete.");
        var settings = new SqlConnectionStringBuilder
        {
            DataSource = Server,
            InitialCatalog = "outsystems",
            UserID = "relay_" + Role,
            Password = Password,
            Encrypt = true,
            TrustServerCertificate = true,
            ConnectTimeout = 3,
            MaxPoolSize = PoolSize,
            ApplicationName = "relay-" + Role
        };
        return new SqlConnection(settings.ConnectionString);
    }

    /// <summary>Return one primary-backed decision, preserving pending identities and commit-time stock.</summary>
    /// <param name="context">Owned response destination.</param>
    /// <param name="connection">Open role-scoped SQL session.</param>
    /// <param name="identity">Stable work identity.</param>
    /// <param name="adjustment">Select the correction receipt resource.</param>
    /// <param name="cancel">Owned operation cancellation.</param>
    /// <param name="timings">Request-owned SQL client duration accumulator.</param>
    /// <returns>Completion after closing the receipt reader.</returns>
    private static async Task WriteReceipt(
        HttpContext context,
        SqlConnection connection,
        Guid identity,
        bool adjustment,
        CancellationToken cancel,
        ServiceTiming timings
    )
    {
        using (var command = new SqlCommand(
            Query(adjustment ? "adjustment-receipt" : "receipt"),
            connection
        ))
        {
            command.CommandTimeout = 3;
            command.Parameters.Add(
                "@request",
                SqlDbType.UniqueIdentifier
            ).Value = identity;
            var json = new System.Text.StringBuilder();
            using (var reader = await timings.Sql(() => command.ExecuteReaderAsync(cancel)))
                while (await timings.Sql(() => reader.ReadAsync(cancel))) json.Append(reader.GetString(0));
            var serializer = new JavaScriptSerializer();
            var rows = serializer.Deserialize<System.Collections.Generic.Dictionary<string, object>[]>(json.ToString());
            if (rows.Length == 0)
            {
                context.Response.StatusCode = 202;
                context.Response.Write(serializer.Serialize(new
                {
                    requestId = identity.ToString(),
                    state = "queued"
                }));
                return;
            }
            var row = rows[0];
            bool accepted = Convert.ToBoolean(
                row["accepted"],
                CultureInfo.InvariantCulture
            );
            // Normalize SQL's uniqueidentifier text before serializing the durable work identity.
            var result = new System.Collections.Generic.Dictionary<string, object>
            {
                {
                    "requestId",
                    Guid.Parse(
                        Convert.ToString(
                            row["request_id"],
                            CultureInfo.InvariantCulture
                        )
                    ).ToString("D")
                },
                { "itemId", row["item_id"] },
                { "state", accepted ? "complete" : "rejected" },
                { "stock", row["stock"] }
            };
            if (adjustment) result["delta"] = row["delta"];
            context.Response.StatusCode = accepted ? 200 : 409;
            context.Response.Write(serializer.Serialize(result));
        }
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
                    + "relay_inflight" + labels + " " + Math.Max(
                        0,
                        Interlocked.Read(ref inflight) - 1
                    ) + "\n"
                    + "relay_request_seconds_sum" + labels + " " + (Interlocked.Read(ref elapsedTicks) / (double)Stopwatch.Frequency).ToString(
                        "R",
                        CultureInfo.InvariantCulture
                    ) + "\n");
                context.Response.Write("relay_worker_processes_configured " + WorkerProcesses + "\n"
                    + "relay_sql_pool_limit " + PoolSize + "\n"
                    + "relay_sql_pod_connection_budget " + PodConnectionBudget + "\n"
                    + "relay_cpu_limit_millicores " + CpuLimitMillicores + "\n");
                context.Response.Write(Admission.Metrics(ProcessId));
                return;
            }
            bool ready = path == "/readyz";
            bool read = path == "/demo/read/items" && context.Request.HttpMethod == "GET" && Role == "read";
            bool adjustment = path == "/demo/write/inventory-adjustments";
            bool write = (path == "/demo/write/orders" || adjustment) && context.Request.HttpMethod == "POST" && Role == "write";
            bool adjustmentLookup = path.StartsWith(
                "/demo/read/inventory-adjustments/",
                StringComparison.Ordinal
            );
            bool lookup = (path.StartsWith(
                "/demo/read/orders/",
                StringComparison.Ordinal
            ) || adjustmentLookup)
                && context.Request.HttpMethod == "GET" && Role == "read";
            Guid receiptId;
            if (lookup && !Guid.TryParse(
                path.Substring(path.LastIndexOf('/') + 1),
                out receiptId
            ))
            { context.Response.StatusCode = 400; return; }
            if (!ready && !read && !write && !lookup) { context.Response.StatusCode = 404; return; }
            AdaptiveAdmission.Lease lease = await Admission.EnterAsync(
                100,
                CancellationToken.None
            );
            if (lease == null)
            {
                context.Response.StatusCode = 429;
                context.Response.Headers["Retry-After"] = "1";
                return;
            }
            var serviceClock = Stopwatch.StartNew();
            var timings = new ServiceTiming();
            bool dependencyFailed = false;
            try
            {
                using (var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5)))
                using (var connection = Connection())
                {
                    await timings.Sql(() => connection.OpenAsync(timeout.Token));
                    if (lookup)
                    {
                        await WriteReceipt(
                            context,
                            connection,
                            Guid.Parse(path.Substring(path.LastIndexOf('/') + 1)),
                            adjustmentLookup,
                            timeout.Token,
                            timings
                        );
                        return;
                    }
                    Order submitted = null;
                    Guid submittedId = Guid.Empty;
                    using (var command = new SqlCommand(
                        Query(ready ? "ready" : read ? "items" : adjustment ? "adjustment" : "order"),
                        connection
                    ))
                    {
                        command.CommandTimeout = 3;
                        if (write)
                        {
                            if (context.Request.ContentLength > 8192) { context.Response.StatusCode = 413; return; }
                            string body;
                            using (var stream = new StreamReader(context.Request.InputStream))
                            {
                                var buffer = new char[8193];
                                int length = await stream.ReadBlockAsync(
                                    buffer,
                                    0,
                                    buffer.Length
                                );
                                if (length > 8192) { context.Response.StatusCode = 413; return; }
                                body = new string(
                                    buffer,
                                    0,
                                    length
                                );
                            }
                            Order request;
                            try
                            {
                                var data = new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string, object>>(body);
                                object rawId, rawItem, rawDelta;
                                if (data == null || !data.TryGetValue(
                                    "requestId",
                                    out rawId
                                ) || !(rawId is string)
                                    || !data.TryGetValue(
                                        "itemId",
                                        out rawItem
                                    ) || !(rawItem is string)
                                    || data.Count != (adjustment ? 3 : 2))
                                { context.Response.StatusCode = 400; return; }
                                request = new Order
                                {
                                    requestId = (string)rawId,
                                    itemId = (string)rawItem
                                };
                                if (adjustment)
                                {
                                    if (!data.TryGetValue(
                                        "delta",
                                        out rawDelta
                                    ) || !(rawDelta is int))
                                    { context.Response.StatusCode = 400; return; }
                                    request.delta = (int)rawDelta;
                                }
                            }
                            catch (ArgumentException) { context.Response.StatusCode = 400; return; }
                            catch (InvalidOperationException) { context.Response.StatusCode = 400; return; }
                            Guid id;
                            if (request == null || !Guid.TryParse(
                                request.requestId,
                                out id
                            )
                                || (request.itemId != "airwave" && request.itemId != "link" && request.itemId != "field"))
                            { context.Response.StatusCode = 400; return; }
                            if (adjustment && (!request.delta.HasValue || request.delta == 0 || request.delta < -1000000 || request.delta > 1000000))
                            { context.Response.StatusCode = 400; return; }
                            if (!adjustment && request.delta.HasValue) { context.Response.StatusCode = 400; return; }
                            submitted = request;
                            submittedId = id;
                            command.Parameters.Add(
                                "@request",
                                SqlDbType.UniqueIdentifier
                            ).Value = id;
                            command.Parameters.Add(
                                "@item",
                                SqlDbType.NVarChar,
                                32
                            ).Value = request.itemId;
                            if (adjustment) command.Parameters.Add(
                                "@delta",
                                SqlDbType.Int
                            ).Value = request.delta.Value;
                        }
                        if (read)
                        {
                            var rows = new System.Collections.Generic.List<object>();
                            using (var reader = await timings.Sql(() => command.ExecuteReaderAsync(timeout.Token)))
                                while (await timings.Sql(() => reader.ReadAsync(timeout.Token)))
                                    rows.Add(new
                                    {
                                        id = reader.GetString(0),
                                        stock = reader.GetInt32(1)
                                    });
                            context.Response.Write(new JavaScriptSerializer().Serialize(rows));
                        }
                        else
                        {
                            try { await timings.Sql(() => command.ExecuteScalarAsync(timeout.Token)); }
                            catch (SqlException error)
                            {
                                // Business rejection has a committed receipt; payload conflicts retain their diagnostic status.
                                if (error.Number != 50001 || submitted == null) throw;
                            }
                            if (submitted != null) await WriteReceipt(
                                context,
                                connection,
                                submittedId,
                                adjustment,
                                timeout.Token,
                                timings
                            );
                            else context.Response.Write("{\"status\":\"ready\"}");
                        }
                    }
                }
            }
            catch (SqlException error)
            {
                dependencyFailed = error.Number != 50001 && error.Number != 50002;
                throw;
            }
            catch (OperationCanceledException) { dependencyFailed = true; throw; }
            catch (InvalidOperationException) { dependencyFailed = true; throw; }
            finally
            {
                try
                {
                    context.Response.Headers["Server-Timing"] = timings.Header(
                        Role,
                        Runtime["SQL_TARGET_ROLE"] ?? "sql"
                    );
                    context.Response.Headers["X-Outsystems-Controller"] = Runtime["IIS_ADMISSION_MODE"] ?? "pid";
                    context.Response.Headers["X-Outsystems-Sql-Budget"] = WorkerProcesses + ":" + PoolSize + ":" + PodConnectionBudget;
                    if (!ready && (context.Response.StatusCode < 400 || context.Response.StatusCode == 409 || dependencyFailed)) Admission.Observe(
                        serviceClock.Elapsed.TotalMilliseconds,
                        dependencyFailed
                    );
                }
                finally { lease.Dispose(); }
            }
        }
        catch (SqlException error)
        {
            // Keep dependency diagnostics numeric; credentials, endpoints and database messages stay private.
            Interlocked.Exchange(
                ref lastSqlErrorNumber,
                error.Number
            );
            Interlocked.Exchange(
                ref lastSqlErrorClass,
                (int)error.Class
            );
            Interlocked.Exchange(
                ref lastSqlErrorState,
                (int)error.State
            );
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
            Interlocked.Add(
                ref elapsedTicks,
                clock.ElapsedTicks
            );
            Trace.TraceInformation(
                "Relay work finished: role={0} status={1}",
                Role,
                context.Response.StatusCode
            );
        }
    }

    /// <summary>Describe the bounded, idempotent synthetic write request.</summary>
    public sealed class Order
    {
        public string requestId { get; set; }
        public string itemId { get; set; }
        public int? delta { get; set; }
    }
}
