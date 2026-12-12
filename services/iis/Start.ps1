# Configure one bounded IIS worker and preserve the upstream ServiceMonitor exit status.
# inputs: IIS_IP_ADDRESS::string, IIS_PORT::integer; ret::exit_code.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Write-Debug 'Starting the bounded IIS lab operation'
Import-Module WebAdministration
$address = [Environment]::GetEnvironmentVariable('IIS_IP_ADDRESS')
$portText = [Environment]::GetEnvironmentVariable('IIS_PORT')
if ([string]::IsNullOrWhiteSpace($address)) { $address = '*' }
if ([string]::IsNullOrWhiteSpace($portText)) { $portText = '80' }
$port = 0
$parsedAddress = $null
if (-not [int]::TryParse($portText, [ref]$port) -or $port -lt 1 -or $port -gt 65535) { throw 'IIS_PORT requires 1-65535.' }
if ($address -ne '*' -and -not [System.Net.IPAddress]::TryParse($address, [ref]$parsedAddress)) { throw 'IIS_IP_ADDRESS requires a literal address or *.' }
$bindingAddress = if ($address.Contains(':')) { "[$address]" } else { $address }
$binding = Get-WebBinding -Name 'Default Web Site' -Protocol http
Set-WebBinding -Name 'Default Web Site' -BindingInformation $binding.bindingInformation -PropertyName bindingInformation -Value "${bindingAddress}:${port}:"
# One process and sequential recycle preserve the per-pod SQL connection accounting.
Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name queueLength -Value 128
Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name processModel.maxProcesses -Value 1
Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name processModel.shutdownTimeLimit -Value ([TimeSpan]::FromSeconds(30))
Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name recycling.disallowOverlappingRotation -Value $true
Write-Information '[INFO] IIS listener and bounded worker configured' -InformationAction Continue
& 'C:\ServiceMonitor.exe' w3svc
exit $LASTEXITCODE
