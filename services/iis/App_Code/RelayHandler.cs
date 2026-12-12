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
    private static readonly string Role = ReadRole();
    private static readonly string Server = Environment.GetEnvironmentVariable("SQL_SERVER");
    private static readonly string Password = Environment.GetEnvironmentVariable("SQL_PASSWORD");
    private static readonly int PoolSize = ReadPoolSize();
    private static readonly SemaphoreSlim Admission = new SemaphoreSlim(PoolSize, PoolSize);
    private static long completed, failed, inflight, elapsedTicks;

    /// <summary>Allow handler reuse; all request-owned state stays local.</summary>
    public override bool IsReusable { get { return true; } }

    /// <summary>Restrict the runtime role to the two owned routing responsibilities.</summary>
    private static string ReadRole()
    {
        string role = Environment.GetEnvironmentVariable("LAB_ROLE") ?? "read";
        if (role != "read" && role != "write") throw new InvalidOperationException("LAB_ROLE requires read or write.");
        return role;
    }

    /// <summary>Validate the pool ceiling once at application startup.</summary>
    private static int ReadPoolSize()
    {
        int size;
        if (!Int32.TryParse(Environment.GetEnvironmentVariable("SQL_MAX_POOL_SIZE") ?? "8", out size) || size < 1 || size > 64)
            throw new InvalidOperationException("SQL_MAX_POOL_SIZE requires an integer from 1 through 64.");
        return size;
    }

    /// <summary>Read a fixed repository-owned query, independently of request input.</summary>
    private static string Query(string name)
    {
        return File.ReadAllText(Path.Combine(HttpRuntime.AppDomainAppPath, "Queries", name + ".sql"));
    }

    /// <summary>Build the role-specific, bounded, encrypted lab connection contract.</summary>
    private static SqlConnection Connection()
    {
        if (String.IsNullOrEmpty(Server) || String.IsNullOrEmpty(Password) || (Role != "read" && Role != "write"))
            throw new InvalidOperationException("The SQL runtime configuration is incomplete.");
        var settings = new SqlConnectionStringBuilder {
            DataSource = Server, InitialCatalog = "RelayLab", UserID = "relay_" + Role,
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
            if (path == "/metrics")
            {
                context.Response.ContentType = "text/plain; version=0.0.4";
                context.Response.Write("relay_requests_total " + Interlocked.Read(ref completed) + "\n"
                    + "relay_failures_total " + Interlocked.Read(ref failed) + "\n"
                    + "relay_inflight " + Math.Max(0, Interlocked.Read(ref inflight) - 1) + "\n"
                    + "relay_request_seconds_sum " + (Interlocked.Read(ref elapsedTicks) / (double)Stopwatch.Frequency).ToString("R", CultureInfo.InvariantCulture) + "\n");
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
