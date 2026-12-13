using System;
using System.Diagnostics;
using System.Globalization;
using System.Threading.Tasks;

/// <summary>Measure awaited SQL client operations separately from the enclosing admitted request.</summary>
public sealed class ServiceTiming
{
    private readonly Stopwatch application = Stopwatch.StartNew();
    private double sqlMilliseconds;
    private int sqlCalls;

    /// <summary>Measure one awaited SQL operation, retaining failures in the same timing population.</summary>
    /// <typeparam name="T">Driver result type.</typeparam>
    /// <param name="operation">Deferred, request-owned SQL driver operation.</param>
    /// <returns>The unchanged driver result after recording its elapsed client time.</returns>
    public async Task<T> Sql<T>(Func<Task<T>> operation)
    {
        var clock = Stopwatch.StartNew();
        try { return await operation(); }
        finally
        {
            sqlCalls++;
            sqlMilliseconds += clock.Elapsed.TotalMilliseconds;
        }
    }

    /// <summary>Measure connection establishment without inventing a result value.</summary>
    /// <param name="operation">Deferred SQL connection operation.</param>
    /// <returns>Completion after recording success or failure duration.</returns>
    public async Task Sql(Func<Task> operation)
    {
        var clock = Stopwatch.StartNew();
        try { await operation(); }
        finally
        {
            sqlCalls++;
            sqlMilliseconds += clock.Elapsed.TotalMilliseconds;
        }
    }

    /// <summary>Export bounded role aliases and millisecond measurements through Server-Timing.</summary>
    /// <param name="role">Validated read or write IIS role.</param>
    /// <param name="sqlRole">Known SQL reader/writer alias, or sql for an unspecified standalone target.</param>
    /// <returns>Finite application timing and any observed SQL duration, using bounded service aliases.</returns>
    public string Header(
        string role,
        string sqlRole
    )
    {
        if ((role != "read" && role != "write")
            || (sqlRole != "sql-read" && sqlRole != "sql-write" && sqlRole != "sql"))
            throw new ArgumentException("Timing roles require known service aliases.");
        string result = "iis-" + role + ";dur=" + application.Elapsed.TotalMilliseconds.ToString(
            "F3",
            CultureInfo.InvariantCulture
        );
        if (sqlCalls > 0) result += "," + sqlRole + ";dur=" + sqlMilliseconds.ToString(
                "F3",
                CultureInfo.InvariantCulture
            );
        return result;
    }
}
