param(
    [switch]$Apply
)

$ErrorActionPreference = "Stop"

$ExpectedSSID = "SMART_GATE_AI"
$InterfaceAlias = "Wi-Fi"
$Distro = "Ubuntu"
$Port = 1883

Write-Host "===== SMART GATE NETWORK MANAGER ====="

# Verify the expected Wi-Fi network.
$wlan = netsh wlan show interfaces | Out-String
$ssidPattern = "(?m)^\s*SSID\s*:\s*" +
    [regex]::Escape($ExpectedSSID) + "\s*$"

if ($wlan -notmatch $ssidPattern) {
    throw "Connect to SMART_GATE_AI Wi-Fi first."
}

# Detect Windows Wi-Fi IPv4.
$addresses = @(
    Get-NetIPAddress `
        -InterfaceAlias $InterfaceAlias `
        -AddressFamily IPv4 |
    Where-Object {
        $_.AddressState -eq "Preferred" -and
        $_.IPAddress -notlike "169.254.*"
    }
)

if ($addresses.Count -ne 1) {
    throw "Cannot identify a unique Wi-Fi IPv4 address."
}

$WindowsIP = $addresses[0].IPAddress

# Detect WSL IPv4.
$raw = wsl.exe -d $Distro -- ip -4 -o addr show dev eth0

if ($LASTEXITCODE -ne 0) {
    throw "Cannot read WSL network."
}

$match = [regex]::Match(
    ($raw -join " "),
    "inet\s+(\d+\.\d+\.\d+\.\d+)/"
)

if (-not $match.Success) {
    throw "WSL IPv4 not found."
}

$WslIP = $match.Groups[1].Value

Write-Host "SSID       : $ExpectedSSID"
Write-Host "Windows IP : $WindowsIP"
Write-Host "WSL IP     : $WslIP"
Write-Host "MQTT Port  : $Port"

Write-Host "`n===== CURRENT PORTPROXY ====="

netsh interface portproxy show v4tov4

Write-Host "`n===== EXPECTED PORTPROXY ====="

Write-Host "${WindowsIP}:${Port} -> ${WslIP}:${Port}"

if (-not $Apply) {
    Write-Host "`nCHECK MODE: No configuration changed."
    exit 0
}

# Administrator is required for changes.
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()

$principal = New-Object `
    Security.Principal.WindowsPrincipal($identity)

if (-not $principal.IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)) {
    throw "Run PowerShell as Administrator."
}

$service = Get-Service iphlpsvc

if ($service.Status -ne "Running") {
    throw "Windows IP Helper service is not running."
}

# Update only the MQTT mapping on the current Wi-Fi IP.
$current = netsh interface portproxy show v4tov4 |
    Out-String

$pattern = "(?m)^\s*" +
    [regex]::Escape($WindowsIP) +
    "\s+1883\s+(\d+\.\d+\.\d+\.\d+)\s+1883\s*$"

$existing = [regex]::Match($current, $pattern)

if ($existing.Success) {
    if ($existing.Groups[1].Value -eq $WslIP) {
        Write-Host "PASS: MQTT mapping already correct."
        exit 0
    }

    netsh interface portproxy set v4tov4 `
        listenaddress=$WindowsIP `
        listenport=$Port `
        connectaddress=$WslIP `
        connectport=$Port
}
else {
    netsh interface portproxy add v4tov4 `
        listenaddress=$WindowsIP `
        listenport=$Port `
        connectaddress=$WslIP `
        connectport=$Port
}

if ($LASTEXITCODE -ne 0) {
    throw "Portproxy update failed."
}

Write-Host "`n===== UPDATED PORTPROXY ====="

netsh interface portproxy show v4tov4

Write-Host "Verify firewall and MQTT connectivity separately."
