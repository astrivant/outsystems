using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

/// <summary>Declare immutable, finite application-concurrency controls within one worker SQL share.</summary>
public sealed class AdmissionOptions
{
    public readonly bool Enabled;
    public readonly int Minimum;
    public readonly int Initial;
    public readonly int Maximum;
    public readonly int MaximumStep;
    public readonly int QueueLimit;
    public readonly double IntervalSeconds;
    public readonly double TargetMilliseconds;
    public readonly double Proportional;
    public readonly double Integral;
    public readonly double Derivative;
    public readonly double Deadband;
    public readonly double CpuCeiling;
    public readonly double MemoryCeiling;

    /// <summary>Validate every bound before the service starts accepting work.</summary>
    /// <param name="enabled">Enable feedback; false keeps the initial admission ceiling.</param>
    /// <param name="minimum">Lowest active-request ceiling.</param>
    /// <param name="initial">Starting active-request ceiling.</param>
    /// <param name="maximum">Absolute per-worker SQL connection share.</param>
    /// <param name="maximumStep">Largest target change per feedback window.</param>
    /// <param name="queueLimit">Maximum owned waiters.</param>
    /// <param name="intervalSeconds">Minimum feedback sampling window.</param>
    /// <param name="targetMilliseconds">Mean admitted-request latency objective.</param>
    /// <param name="proportional">Dimensionless proportional gain.</param>
    /// <param name="integral">Integral gain per second.</param>
    /// <param name="derivative">Filtered measurement-derivative gain in seconds.</param>
    /// <param name="deadband">Normalized latency-error interval held steady.</param>
    /// <param name="cpuCeiling">Effective CPU-share utilization ceiling.</param>
    /// <param name="memoryCeiling">Worker memory-share utilization ceiling.</param>
    public AdmissionOptions(
        bool enabled,
        int minimum,
        int initial,
        int maximum,
        int maximumStep,
        int queueLimit,
        double intervalSeconds,
        double targetMilliseconds,
        double proportional,
        double integral,
        double derivative,
        double deadband,
        double cpuCeiling,
        double memoryCeiling
    )
    {
        if (minimum < 1
            || minimum > initial
            || initial > maximum
            || maximum > 64
            || maximumStep < 1
            || maximumStep > maximum
            || queueLimit < 0
            || queueLimit > 1024)
            throw new ArgumentException("Admission counts exceed their supported bounds.");
        foreach (double value in new[]
        {
            intervalSeconds,
            targetMilliseconds,
            proportional,
            integral,
            derivative,
            deadband,
            cpuCeiling,
            memoryCeiling
        })
            if (Double.IsNaN(value) || Double.IsInfinity(value) || value < 0)
                throw new ArgumentException("Admission controls require finite nonnegative values.");
        if (intervalSeconds < 0.1
            || intervalSeconds > 60
            || targetMilliseconds < 1
            || targetMilliseconds > 30000
            || proportional > 10
            || integral > 10
            || derivative > 10
            || deadband > 0.5
            || cpuCeiling < 0.1
            || cpuCeiling > 1
            || memoryCeiling < 0.1
            || memoryCeiling > 1)
            throw new ArgumentException("Admission feedback controls exceed their supported bounds.");
        Enabled = enabled;
        Minimum = minimum;
        Initial = initial;
        Maximum = maximum;
        MaximumStep = maximumStep;
        QueueLimit = queueLimit;
        IntervalSeconds = intervalSeconds;
        TargetMilliseconds = targetMilliseconds;
        Proportional = proportional;
        Integral = integral;
        Derivative = derivative;
        Deadband = deadband;
        CpuCeiling = cpuCeiling;
        MemoryCeiling = memoryCeiling;
    }
}

/// <summary>Carry observed process resource fractions from the runtime measurement boundary.</summary>
public sealed class AdmissionPressure
{
    public readonly double Cpu;
    public readonly double Memory;

    /// <summary>Require bounded nonnegative measurements; fractions above one express oversubscription.</summary>
    /// <param name="cpu">Effective CPU-share fraction.</param>
    /// <param name="memory">Worker memory-share fraction.</param>
    public AdmissionPressure(
        double cpu,
        double memory
    )
    {
        if (Double.IsNaN(cpu)
            || Double.IsInfinity(cpu)
            || Double.IsNaN(memory)
            || Double.IsInfinity(memory)
            || cpu < 0
            || memory < 0)
            throw new ArgumentException("Resource measurements require finite nonnegative fractions.");
        Cpu = cpu;
        Memory = memory;
    }
}

/// <summary>Apply explicit-time PID feedback with anti-windup, deadband and throughput rollback.</summary>
public sealed class AdmissionController
{
    private readonly AdmissionOptions options;
    private double accumulated, previousLatency, derivative, fractional;
    private double previousRate;
    private int previousLimit;
    private bool previousDemand;
    private int cooldown;
    private bool recoveringDown;
    public int SearchCeiling { get; private set; }
    public int ProbeWait { get; private set; }
    public int Limit { get; private set; }
    public long Adjustments { get; private set; }
    public double LastRate { get; private set; }
    public double LastLatency { get; private set; }
    public double LastCpu { get; private set; }
    public double LastMemory { get; private set; }
    public string Reason { get; private set; }

    /// <summary>Start at the explicitly admitted concurrency; the caller serializes updates.</summary>
    /// <param name="settings">Validated immutable controls.</param>
    public AdmissionController(AdmissionOptions settings)
    {
        if (settings == null) throw new ArgumentNullException("settings");
        options = settings;
        Limit = settings.Initial;
        previousLimit = Limit;
        SearchCeiling = settings.Maximum;
        Reason = settings.Enabled ? "starting" : "static";
    }

    /// <summary>Maximize observed successful completions within latency and resource budgets.</summary>
    /// <param name="seconds">Elapsed sample-window seconds.</param>
    /// <param name="completions">Completed business requests.</param>
    /// <param name="faults">Dependency/time-budget failures, excluding stock rejections.</param>
    /// <param name="meanMilliseconds">Mean admitted business-request duration.</param>
    /// <param name="demand">Observed saturation, waiting work or queue rejection.</param>
    /// <param name="pressure">Observed process resource fractions.</param>
    /// <returns>The next bounded ceiling; existing requests keep their leases.</returns>
    public int Update(
        double seconds,
        int completions,
        int faults,
        double meanMilliseconds,
        bool demand,
        AdmissionPressure pressure
    )
    {
        if (Double.IsNaN(seconds)
            || Double.IsInfinity(seconds)
            || seconds <= 0
            || completions < 0
            || faults < 0
            || faults > completions
            || Double.IsNaN(meanMilliseconds)
            || Double.IsInfinity(meanMilliseconds)
            || meanMilliseconds < 0)
            throw new ArgumentException("Feedback measurements exceed the sample domain.");
        if (pressure == null) throw new ArgumentNullException("pressure");
        LastCpu = pressure.Cpu;
        LastMemory = pressure.Memory;
        LastRate = (completions - faults) / seconds;
        LastLatency = meanMilliseconds;
        int before = Limit;
        if (!options.Enabled) return Limit;
        if (completions == 0) { Reason = "idle"; return Limit; }

        // Resource/failure backoff has priority over optimization and clears stored upward pressure.
        bool overloaded = faults > 0
            || pressure.Cpu >= options.CpuCeiling
            || pressure.Memory >= options.MemoryCeiling;
        bool regression = previousDemand
            && demand
            && previousRate > 0
            && LastRate < previousRate * 0.98
            && meanMilliseconds > previousLatency;
        if (overloaded || regression)
        {
            Limit = Math.Max(
                options.Minimum,
                Limit - options.MaximumStep
            );
            accumulated = fractional = derivative = 0;
            cooldown = 2;
            recoveringDown = overloaded || before <= previousLimit;
            SearchCeiling = Limit;
            ProbeWait = 10;
            Reason = overloaded ? "pressure" : "throughput-rollback";
        }
        else if (recoveringDown && demand)
        {
            // Continue a downward capacity search while completed rate holds or improves.
            // Restore the previous target when a further reduction loses useful throughput.
            if (before < previousLimit && previousRate > 0 && LastRate < previousRate * 0.98)
            {
                Limit = Math.Min(
                    options.Maximum,
                    previousLimit
                );
                recoveringDown = false;
                Reason = "throughput-restore";
            }
            else
            {
                Limit = Math.Max(
                    options.Minimum,
                    before - options.MaximumStep
                );
                recoveringDown = before > options.Minimum;
                Reason = "throughput-search";
            }
            SearchCeiling = Limit;
            ProbeWait = 10;
            accumulated = fractional = derivative = 0;
        }
        else if (demand)
        {
            double error = (options.TargetMilliseconds - meanMilliseconds) / options.TargetMilliseconds;
            double slope = previousLatency > 0
                ? -(meanMilliseconds - previousLatency) / (options.TargetMilliseconds * seconds)
                : 0;
            derivative = 0.75 * derivative + 0.25 * slope;
            double proposedIntegral = Math.Max(
                -options.Maximum,
                Math.Min(
                    options.Maximum,
                    accumulated + error * seconds
                )
            );
            // Integrate only toward the admissible range; hold small errors and post-backoff growth.
            if (Math.Abs(error) <= options.Deadband) { Reason = "deadband"; fractional = 0; }
            else
            {
                if ((Limit < options.Maximum || error < 0)
                    && (Limit > options.Minimum || error > 0)) accumulated = proposedIntegral;
                if ((Limit == options.Maximum && error > 0)
                    || (Limit == options.Minimum && error < 0)) accumulated = 0;
                double step = options.Proportional * error
                    + options.Integral * accumulated
                    + options.Derivative * derivative;
                step = Math.Max(
                    -options.MaximumStep,
                    Math.Min(
                        options.MaximumStep,
                        step
                    )
                );
                if (Limit >= SearchCeiling && step > 0)
                {
                    if (ProbeWait > 0)
                    {
                        step = 0;
                        accumulated = fractional = 0;
                    }
                    else SearchCeiling = Math.Min(
                        options.Maximum,
                        SearchCeiling + options.MaximumStep
                    );
                }
                if (cooldown > 0 && step > 0) step = 0;
                fractional = Math.Max(
                    -options.MaximumStep,
                    Math.Min(
                        options.MaximumStep,
                        fractional + step
                    )
                );
                int movement = (int)fractional;
                Limit = Math.Max(
                    options.Minimum,
                    Math.Min(
                        options.Maximum,
                        Limit + movement
                    )
                );
                fractional -= movement;
                if (Limit == options.Minimum || Limit == options.Maximum) fractional = 0;
                Reason = "pid";
            }
        }
        else { accumulated = fractional = derivative = 0; Reason = "demand-hold"; }
        if (cooldown > 0) cooldown--;
        if (ProbeWait > 0) ProbeWait--;
        if (Limit != before) Adjustments++;
        previousLimit = before;
        previousDemand = demand;
        previousRate = LastRate;
        previousLatency = meanMilliseconds;
        return Limit;
    }
}

/// <summary>Own bounded FIFO admission and cooperative release without modifying CLR thread-pool settings.</summary>
public sealed class AdaptiveAdmission
{
    private readonly object sync = new object();
    private readonly AdmissionOptions options;
    private readonly Func<double> clock;
    private readonly Func<AdmissionPressure> resources;
    private readonly AdmissionController controller;
    private readonly LinkedList<Waiter> waiting = new LinkedList<Waiter>();
    private int active, peak, completed, faults;
    private long rejected, queued;
    private double started, duration;
    private bool closed, demanded;

    private sealed class Waiter
    {
        public readonly TaskCompletionSource<Lease> Result = new TaskCompletionSource<Lease>(TaskCreationOptions.RunContinuationsAsynchronously);
        public LinkedListNode<Waiter> Node;
    }

    /// <summary>Own exactly one acquired request slot; repeated disposal is harmless.</summary>
    public sealed class Lease : IDisposable
    {
        private AdaptiveAdmission owner;
        internal Lease(AdaptiveAdmission admission) { owner = admission; }
        /// <summary>Release the acquired slot once; repeated calls preserve the active count.</summary>
        public void Dispose()
        {
            AdaptiveAdmission admission = Interlocked.Exchange(
                ref owner,
                null
            );
            if (admission != null) admission.Release();
        }
    }

    /// <summary>Resolve clocks and sensors once at the host boundary, enabling deterministic tests.</summary>
    /// <param name="settings">Finite SQL-backed admission bounds.</param>
    /// <param name="now">Monotonic seconds supplied by the host.</param>
    /// <param name="pressure">Bounded process sampling supplied by the host.</param>
    public AdaptiveAdmission(
        AdmissionOptions settings,
        Func<double> now,
        Func<AdmissionPressure> pressure
    )
    {
        if (settings == null || now == null || pressure == null) throw new ArgumentNullException("admission inputs");
        options = settings;
        clock = now;
        resources = pressure;
        controller = new AdmissionController(settings);
        started = now();
    }

    /// <summary>Acquire one slot or wait within both an owned queue bound and caller cancellation.</summary>
    /// <param name="milliseconds">Maximum queue wait, excluding service time.</param>
    /// <param name="cancel">Caller cancellation or host shutdown.</param>
    /// <returns>An owned lease, or null on overload, timeout, cancellation or shutdown.</returns>
    public async Task<Lease> EnterAsync(
        int milliseconds,
        CancellationToken cancel
    )
    {
        if (milliseconds < 1 || milliseconds > 30000) throw new ArgumentOutOfRangeException("milliseconds");
        Waiter waiter;
        lock (sync)
        {
            if (closed || cancel.IsCancellationRequested) return null;
            if (active < controller.Limit && waiting.Count == 0)
            {
                active++;
                peak = Math.Max(
                    peak,
                    active
                );
                return new Lease(this);
            }
            demanded = true;
            if (waiting.Count >= options.QueueLimit) { rejected++; return null; }
            waiter = new Waiter();
            waiter.Node = waiting.AddLast(waiter);
            queued++;
        }
        using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancel))
        {
            deadline.CancelAfter(milliseconds);
            using (deadline.Token.Register(() => Cancel(waiter)))
                return await waiter.Result.Task.ConfigureAwait(false);
        }
    }

    /// <summary>Remove only a still-waiting claim; a granted lease keeps its owner.</summary>
    /// <param name="waiter">Queue claim associated with the caller cancellation.</param>
    private void Cancel(Waiter waiter)
    {
        lock (sync)
        {
            if (waiter.Node.List == null) return;
            waiting.Remove(waiter.Node);
            rejected++;
            waiter.Result.TrySetResult(null);
        }
    }

    /// <summary>Return one owned slot and admit FIFO waiters within the current target.</summary>
    private void Release()
    {
        lock (sync)
        {
            active--;
            Wake();
        }
    }

    /// <summary>Grant waiting claims while holding the admission lock.</summary>
    private void Wake()
    {
        while (!closed && active < controller.Limit && waiting.First != null)
        {
            Waiter waiter = waiting.First.Value;
            waiting.RemoveFirst();
            active++;
            peak = Math.Max(
                peak,
                active
            );
            waiter.Result.TrySetResult(new Lease(this));
        }
    }

    /// <summary>Record one admitted business outcome and update only after a complete feedback window.</summary>
    /// <param name="milliseconds">Admitted service duration, excluding queue wait.</param>
    /// <param name="failed">Dependency or time-budget failure.</param>
    public void Observe(
        double milliseconds,
        bool failed
    )
    {
        if (Double.IsNaN(milliseconds) || Double.IsInfinity(milliseconds) || milliseconds < 0)
            throw new ArgumentOutOfRangeException("milliseconds");
        lock (sync)
        {
            completed++;
            if (failed) faults++;
            duration += milliseconds;
            double now = clock();
            double elapsed = now - started;
            if (elapsed < options.IntervalSeconds) return;
            controller.Update(
                elapsed,
                completed,
                faults,
                duration / completed,
                demanded || peak >= controller.Limit,
                resources()
            );
            started = now;
            completed = faults = 0;
            duration = 0;
            peak = active;
            demanded = waiting.Count > 0;
            Wake();
        }
    }

    /// <summary>Return one coherent, payload-free status snapshot.</summary>
    /// <returns>Finite application slot counts and observed controller outcomes.</returns>
    public object Snapshot()
    {
        lock (sync) return new
        {
            mode = options.Enabled ? "pid" : "static",
            limit = controller.Limit,
            maximum = options.Maximum,
            minimum = options.Minimum,
            active = active,
            waiting = waiting.Count,
            queueLimit = options.QueueLimit,
            queued = queued,
            rejected = rejected,
            adjustments = controller.Adjustments,
            completedPerSecond = controller.LastRate,
            meanMilliseconds = controller.LastLatency,
            cpuFraction = controller.LastCpu,
            memoryFraction = controller.LastMemory,
            reason = controller.Reason,
            searchCeiling = controller.SearchCeiling,
            probeWaitWindows = controller.ProbeWait,
            closed = closed
        };
    }

    /// <summary>Render bounded process-labelled metrics from one coherent local snapshot.</summary>
    /// <param name="processId">Owned worker process identifier.</param>
    /// <returns>Prometheus gauges and cumulative admission counters.</returns>
    public string Metrics(int processId)
    {
        lock (sync)
        {
            string label = "{process_id=\"" + processId.ToString(CultureInfo.InvariantCulture) + "\"} ";
            var values = new Dictionary<string, double>
            {
                { "relay_admission_limit", controller.Limit },
                { "relay_admission_maximum", options.Maximum },
                { "relay_admission_search_ceiling", controller.SearchCeiling },
                { "relay_admission_probe_wait_windows", controller.ProbeWait },
                { "relay_admission_active", active },
                { "relay_admission_waiting", waiting.Count },
                { "relay_admission_queue_limit", options.QueueLimit },
                { "relay_admission_rejected_total", rejected },
                { "relay_admission_queued_total", queued },
                { "relay_admission_adjustments_total", controller.Adjustments },
                { "relay_admission_completed_per_second", controller.LastRate },
                { "relay_admission_mean_seconds", controller.LastLatency / 1000 },
                { "relay_admission_cpu_fraction", controller.LastCpu },
                { "relay_admission_memory_fraction", controller.LastMemory },
                { "relay_admission_closed", closed ? 1 : 0 }
            };
            var result = new StringBuilder();
            foreach (var pair in values)
                result.Append(pair.Key).Append(label).Append(pair.Value.ToString(
                    "R",
                    CultureInfo.InvariantCulture
                )).Append('\n');
            return result.ToString();
        }
    }

    /// <summary>Stop admission and release every queued caller; existing leases drain cooperatively.</summary>
    public void Close()
    {
        lock (sync)
        {
            closed = true;
            while (waiting.First != null)
            {
                Waiter waiter = waiting.First.Value;
                waiting.RemoveFirst();
                waiter.Result.TrySetResult(null);
            }
        }
    }
}
