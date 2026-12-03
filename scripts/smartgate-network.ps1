param(
    [switch]$Apply,
    [switch]$Verify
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


if ($Verify) {
    $current = netsh interface portproxy show v4tov4 |
        Out-String

    if ($LASTEXITCODE -ne 0) {
        throw "Cannot inspect portproxy"
    }

    $expected = "(?m)^\s*" +
        [regex]::Escape($WindowsIP) +
        "\s+1883\s+" +
        [regex]::Escape($WslIP) +
        "\s+1883\s*$"

    if ($current -notmatch $expected) {
        throw "MQTT portproxy needs synchronization."
    }

    if ((Get-Service iphlpsvc).Status -ne "Running") {
        throw "Windows IP Helper is not running."
    }

    foreach ($name in @(
        "SmartGate MQTT ESP32",
        "SmartGate MQTT LAN 1883"
    )) {
        $rules = @(Get-NetFirewallRule -DisplayName $name)

        if ($rules.Count -ne 1) {
            throw "Firewall rule missing or duplicated: $name"
        }

        $rule = $rules[0]
        $address = $rule | Get-NetFirewallAddressFilter
        $portFilter = $rule | Get-NetFirewallPortFilter
        $interface = $rule | Get-NetFirewallInterfaceFilter

        if (
            $rule.Enabled -ne "True" -or
            $rule.Action -ne "Allow" -or
            $rule.Direction -ne "Inbound" -or
            $portFilter.Protocol -ne "TCP" -or
            $portFilter.LocalPort -ne "1883" -or
            $address.LocalAddress -notcontains $WindowsIP -or
            $address.RemoteAddress -notcontains "LocalSubnet" -or
            $interface.InterfaceAlias -notcontains $InterfaceAlias
        ) {
            throw "Firewall needs synchronization: $name"
        }
    }

    Write-Host "WINDOWS NETWORK VERIFICATION: PASS"
    exit 0
}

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


# Verify existing dedicated firewall rules.
$RuleNames = @(
    "SmartGate MQTT ESP32",
    "SmartGate MQTT LAN 1883"
)

foreach ($name in $RuleNames) {
    $rules = @(Get-NetFirewallRule -DisplayName $name)

    if ($rules.Count -ne 1) {
        throw "Expected exactly one firewall rule: $name"
    }

    $filter = $rules[0] | Get-NetFirewallPortFilter

    if ($filter.Protocol -ne "TCP" -or
        $filter.LocalPort -ne "1883") {
        throw "Unexpected firewall port configuration: $name"
    }
}

$current = netsh interface portproxy show v4tov4 |
    Out-String

if ($LASTEXITCODE -ne 0) {
    throw "Cannot inspect portproxy"
}

$pattern = "(?m)^\s*" +
    [regex]::Escape($WindowsIP) +
    "\s+1883\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+)\s*$"

$existing = [regex]::Match($current, $pattern)

if ($existing.Success) {
    if ($existing.Groups[1].Value -ne $WslIP -or
        $existing.Groups[2].Value -ne "1883") {

        netsh interface portproxy set v4tov4 `
            listenaddress=$WindowsIP `
            listenport=$Port `
            connectaddress=$WslIP `
            connectport=$Port

        if ($LASTEXITCODE -ne 0) {
            throw "Portproxy update failed"
        }
    }
}
else {
    netsh interface portproxy add v4tov4 `
        listenaddress=$WindowsIP `
        listenport=$Port `
        connectaddress=$WslIP `
        connectport=$Port

    if ($LASTEXITCODE -ne 0) {
        throw "Portproxy creation failed"
    }
}

foreach ($name in $RuleNames) {
    Set-NetFirewallRule `
        -DisplayName $name `
        -Enabled True `
        -Direction Inbound `
        -Action Allow `
        -InterfaceAlias $InterfaceAlias `
        -LocalAddress $WindowsIP `
        -RemoteAddress LocalSubnet
}

$updated = netsh interface portproxy show v4tov4 |
    Out-String

$verified = [regex]::Match($updated, $pattern)

if (-not $verified.Success -or
    $verified.Groups[1].Value -ne $WslIP -or
    $verified.Groups[2].Value -ne "1883") {
    throw "Portproxy verification failed"
}

foreach ($name in $RuleNames) {
    $rule = Get-NetFirewallRule -DisplayName $name
    $address = $rule | Get-NetFirewallAddressFilter

    if ($address.LocalAddress -notcontains $WindowsIP -or
        $address.RemoteAddress -notcontains "LocalSubnet" -or
        $rule.Enabled -ne "True" -or
        $rule.Action -ne "Allow") {
        throw "Firewall verification failed: $name"
    }
}

Write-Host "PORTPROXY SYNC: PASS"
Write-Host "FIREWALL SYNC: PASS"
Write-Host "WINDOWS NETWORK UPDATE: PASS"
Write-Host "MQTT connectivity requires a running broker."
