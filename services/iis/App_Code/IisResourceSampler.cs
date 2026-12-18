using System;
using System.Diagnostics;

/// <summary>Measure the current worker against its explicit CPU and private-memory shares.</summary>
public sealed class IisResourceSampler
{
    private readonly double cpuCores;
    private double previousCpu;
    private double previousTime;
    public readonly long MemoryBudgetBytes;

    /// <summary>Resolve resource shares once; the admission owner serializes later sampling.</summary>
    /// <param name="millicores">Pod CPU limit.</param>
    /// <param name="processes">Configured worker count.</param>
    /// <param name="memoryBytes">Pod memory limit; zero represents an unknown standalone budget.</param>
    /// <param name="reservePercent">Memory kept outside worker private-memory shares.</param>
    public IisResourceSampler(
        int millicores,
        int processes,
        long memoryBytes,
        int reservePercent
    )
    {
        if (millicores < 1
            || processes < 1
            || memoryBytes < 0
            || reservePercent < 0
            || reservePercent > 90)
            throw new ArgumentException("Worker resource shares are invalid.");
        cpuCores = millicores / (1000.0 * processes);
        MemoryBudgetBytes = (long)(memoryBytes * ((100 - reservePercent) / 100.0) / processes);
        previousTime = Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency;
        using (var process = Process.GetCurrentProcess()) previousCpu = process.TotalProcessorTime.TotalSeconds;
    }

    /// <summary>Read process counters without changing thread affinity or collecting remote data.</summary>
    /// <returns>CPU and memory fractions; an unknown memory share reports zero with an explicit zero budget in status.</returns>
    public AdmissionPressure Sample()
    {
        double now = Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency;
        using (var process = Process.GetCurrentProcess())
        {
            double cpu = process.TotalProcessorTime.TotalSeconds;
            double elapsed = Math.Max(
                0.000001,
                now - previousTime
            );
            double utilization = Math.Max(
                0,
                cpu - previousCpu
            ) / (elapsed * cpuCores);
            previousTime = now;
            previousCpu = cpu;
            double memory = MemoryBudgetBytes > 0 ? process.PrivateMemorySize64 / (double)MemoryBudgetBytes : 0;
            return new AdmissionPressure(
                utilization,
                memory
            );
        }
    }
}
