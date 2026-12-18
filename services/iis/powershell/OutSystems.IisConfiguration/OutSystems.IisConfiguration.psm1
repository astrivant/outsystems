using module OutSystems.Environment

# Validate listener placement independently of IIS administration and process execution.
class IisListenerConfiguration {
    [string] $Address
    [int] $Port

    # Source::hashtable -> configuration; preserves the established wildcard/80 defaults.
    IisListenerConfiguration([hashtable] $source) {
        $listenerAddress = [string]$source['IIS_IP_ADDRESS']
        $portText = [string]$source['IIS_PORT']
        if ([string]::IsNullOrWhiteSpace($listenerAddress)) { $listenerAddress = '*' }
        if ([string]::IsNullOrWhiteSpace($portText)) { $portText = '80' }
        $listenerPort = 0
        $parsedAddress = $null
        if (-not [int]::TryParse($portText, [ref]$listenerPort) -or $listenerPort -lt 1 -or $listenerPort -gt 65535) {
            throw [ArgumentException]::new('IIS_PORT requires 1-65535.')
        }
        if ($listenerAddress -ne '*' -and -not [Net.IPAddress]::TryParse($listenerAddress, [ref]$parsedAddress)) {
            throw [ArgumentException]::new('IIS_IP_ADDRESS requires a literal address or *.')
        }
        $this.Address = $listenerAddress
        $this.Port = $listenerPort
    }

    # ret::IisListenerConfiguration; resolve the two selected process inputs once.
    static [IisListenerConfiguration] FromEnvironment() {
        return [IisListenerConfiguration]::new([ProcessEnvironment]::Read(@('IIS_IP_ADDRESS', 'IIS_PORT')))
    }

    # ret::string; render the IIS binding with IPv6 brackets and an empty host header.
    [string] Binding() {
        $bindingAddress = if ($this.Address.Contains(':')) { '[' + $this.Address + ']' } else { $this.Address }
        return $bindingAddress + ':' + $this.Port + ':'
    }
}
