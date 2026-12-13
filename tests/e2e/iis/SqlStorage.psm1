# Select existing SQL-compatible storage before the disposable instance installer runs.
Set-StrictMode -Version Latest

function Get-FixtureSectorSize {
    <#
    .SYNOPSIS
    Parse the documented fsutil sector fields and preserve the largest physical value.
    .PARAMETER Lines
    Native fsutil output for one already-observed volume.
    .OUTPUTS
    System.Int64. Largest logical/physical sector size; missing or repeated fields fail closed.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory)][AllowEmptyCollection()][string[]]$Lines)

    $fields = @{}
    foreach ($line in $Lines) {
        if ($line -match '^\s*(LogicalBytesPerSector|PhysicalBytesPerSectorForAtomicity|PhysicalBytesPerSectorForPerformance)\s*:\s*(\d+)\s*$') {
            $name = $Matches[1]
            if ($fields.ContainsKey($name)) { throw 'SQL fixture sector evidence repeats a required field.' }
            $fields[$name] = [long]::Parse($Matches[2], [Globalization.CultureInfo]::InvariantCulture)
        }
    }
    if ($fields.Count -ne 3 -or @($fields.Values | Where-Object { $_ -le 0 }).Count -gt 0) {
        throw 'SQL fixture sector evidence requires all three positive sector fields.'
    }
    return [long]($fields.Values | Measure-Object -Maximum).Maximum
}

function Read-FixtureSectorInfo {
    <#
    .SYNOPSIS
    Query one local drive through the documented Windows filesystem diagnostic.
    .PARAMETER Volume
    Validated drive-letter root, with zero path or command interpolation.
    .OUTPUTS
    System.String[]. Native sector fields; an unavailable or failed query remains a failure.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory)][ValidatePattern('^[A-Z]:$')][string]$Volume)

    $lines = & fsutil fsinfo sectorinfo $Volume 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'The Windows sector query failed for this SQL fixture candidate.' }
    return @($lines)
}

function Get-FixtureSqlStorage {
    <#
    .SYNOPSIS
    Choose a healthy fixed NTFS volume with supported sectors and retain an owner-scoped SQL root.
    .PARAMETER Instance
    Validated fixture instance derived from its journal owner.
    .PARAMETER Volumes
    One authoritative Get-Volume snapshot from the disposable Windows host.
    .PARAMETER ReadSectors
    Native read boundary; isolated tests supply independent recorded sector observations.
    .OUTPUTS
    System.Management.Automation.PSCustomObject. Drive, SectorBytes and Root; unavailable candidates are excluded.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidatePattern('^RELAY[a-f0-9]{8}$')][string]$Instance,
        [Parameter(Mandatory)][AllowEmptyCollection()][object[]]$Volumes,
        [scriptblock]$ReadSectors = { param([string]$Volume) Read-FixtureSectorInfo -Volume $Volume }
    )

    [Console]::Error.WriteLine('[INFO] SQL fixture compatible-volume selection started')
    $candidates = @($Volumes | Where-Object {
        [string]$_.DriveLetter -match '^[a-zA-Z]$' `
            -and [string]$_.DriveType -eq 'Fixed' `
            -and [string]$_.FileSystemType -eq 'NTFS' `
            -and [string]$_.HealthStatus -eq 'Healthy' `
            -and [long]$_.SizeRemaining -ge 6GB
    } | Sort-Object DriveLetter)
    if ($candidates.Count -gt 26) { throw 'SQL fixture volume discovery exceeds the drive-letter domain.' }
    $seen = @{}
    foreach ($candidate in $candidates) {
        $drive = ([string]$candidate.DriveLetter).ToUpperInvariant() + ':'
        if ($seen.ContainsKey($drive)) { throw 'SQL fixture volume discovery returned a repeated drive letter.' }
        $seen[$drive] = $true
        try { $sector = Get-FixtureSectorSize -Lines @(& $ReadSectors $drive) }
        catch [Management.Automation.RuntimeException] {
            [Console]::Error.WriteLine('[INFO] SQL fixture sector observation unavailable: drive=' + $drive)
            continue
        }
        [Console]::Error.WriteLine('[INFO] SQL fixture storage observed: drive=' + $drive + ' sector_bytes=' + $sector)
        if ($sector -eq 512 -or $sector -eq 4096) {
            [Console]::Error.WriteLine('[INFO] SQL fixture compatible volume selected: drive=' + $drive)
            return [pscustomobject]@{ Drive = $drive; SectorBytes = $sector; Root = $drive + '\OutSystemsE2E\' + $Instance }
        }
    }
    throw 'SQL fixture requires an existing healthy fixed NTFS volume with 512/4096-byte sectors and 6 GiB free before installation.'
}

Export-ModuleMember -Function Get-FixtureSectorSize, Get-FixtureSqlStorage
