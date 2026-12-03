param(
    [switch]$Check
)

$ErrorActionPreference = "Stop"

$Port = 42100
$KeyFile = "$env:USERPROFILE\SmartGateSecrets\discovery.key"

$wlan = netsh wlan show interfaces | Out-String

if ($wlan -notmatch "(?m)^\s*SSID\s*:\s*SMART_GATE_AI\s*$") {
    throw "Unexpected Wi-Fi network"
}

$addresses = @(
    Get-NetIPAddress -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
    Where-Object {
        $_.AddressState -eq "Preferred" -and
        $_.IPAddress -notlike "169.254.*"
    }
)

if ($addresses.Count -ne 1) {
    throw "Cannot identify Wi-Fi IPv4"
}

$ip = $addresses[0].IPAddress

if ($addresses[0].PrefixLength -ne 24) {
    throw "Discovery currently supports /24 networks only"
}

$hex = (Get-Content $KeyFile -Raw).Trim()

if ($hex -notmatch '^[a-fA-F0-9]{64}$') {
    throw "Invalid discovery key"
}

[byte[]]$key = @(
    for ($i = 0; $i -lt 64; $i += 2) {
        [Convert]::ToByte($hex.Substring($i, 2), 16)
    }
)

$hmac = New-Object System.Security.Cryptography.HMACSHA256
$hmac.Key = $key

function Get-Signature([string]$message) {
    $bytes = [Text.Encoding]::UTF8.GetBytes($message)
    $hash = $hmac.ComputeHash($bytes)

    return [BitConverter]::ToString($hash).Replace("-", "").ToLower()
}

Write-Host "DISCOVERY IP: $ip"
Write-Host "DISCOVERY UDP PORT: $Port"

if ($Check) {
    Write-Host "DISCOVERY CONFIGURATION: PASS"
    $hmac.Dispose()
    exit 0
}

$udp = New-Object System.Net.Sockets.UdpClient

$udp.Client.Bind(
    [System.Net.IPEndPoint]::new(
        [System.Net.IPAddress]::Any,
        $Port
    )
)

$remote = [System.Net.IPEndPoint]::new(
    [System.Net.IPAddress]::Any,
    0
)

$subnet = $ip.Substring(0, $ip.LastIndexOf("."))

Write-Host "DISCOVERY RESPONDER: LISTENING"

try {
    while ($true) {
        $data = $udp.Receive([ref]$remote)

        if ($data.Length -gt 128) {
            continue
        }

        if (-not $remote.Address.ToString().StartsWith("$subnet.")) {
            continue
        }

        $request = [Text.Encoding]::UTF8.GetString($data)

        if ($request -notmatch '^SG1\|([a-f0-9]{32})$') {
            continue
        }

        $nonce = $Matches[1]

        $payload = "SG1|$nonce|$ip|1883"
        $signature = Get-Signature $payload

        $reply = [Text.Encoding]::UTF8.GetBytes(
            "$payload|$signature"
        )

        $null = $udp.Send(
            $reply,
            $reply.Length,
            $remote
        )

        Write-Host "DISCOVERY REPLY: $($remote.Address)"
    }
}
finally {
    $udp.Dispose()
    $hmac.Dispose()
}
