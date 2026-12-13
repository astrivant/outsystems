# Resolve process inputs at the owning entrypoint and pass snapshots to configuration classes.
class ProcessEnvironment {
    # Names::string[] -> snapshot::hashtable; reads each selected name once and preserves missing values.
    static [hashtable] Read([string[]] $names) {
        $snapshot = @{}
        foreach ($name in $names) {
            $snapshot[$name] = [Environment]::GetEnvironmentVariable($name)
        }
        return $snapshot
    }
}
