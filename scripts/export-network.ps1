param(
    [switch]$Discover
)

$ErrorActionPreference = "Stop"
$Folder = "C:\SmartGate"
$CameraMAC = "2C-CC-7A-2C-05-F8"

New-Item -ItemType Directory -Path $Folder -Force | Out-Null

$wlan = netsh wlan show interfaces | Out-String

if ($wlan -notmatch "(?m)^\s*SSID\s*:\s*SMART_GATE_AI\s*$") {
    throw "Unexpected Wi-Fi network"
}

$config = @(
    Get-NetIPAddress -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
    Where-Object {
        $_.AddressState -eq "Preferred" -and
        $_.IPAddress -notlike "169.254.*"
    }
)

if ($config.Count -ne 1) {
    throw "Cannot identify unique Wi-Fi IPv4"
}

$ip = $config[0].IPAddress
$prefix = $config[0].PrefixLength

function Get-Neighbors {
    Get-NetNeighbor -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
    Where-Object {
        $_.State -in @("Reachable", "Stale", "Delay", "Probe")
    } |
    Select-Object IPAddress, LinkLayerAddress,
        @{N="State";E={$_.State.ToString()}}
}


# Probe the last known camera address first.
$KnownCameraIP = "10.85.228.155"

if (
    $prefix -eq 24 -and
    $KnownCameraIP.Substring(0, $KnownCameraIP.LastIndexOf(".")) -eq
    $ip.Substring(0, $ip.LastIndexOf("."))
) {
    $client = New-Object System.Net.Sockets.TcpClient

    try {
        $task = $client.ConnectAsync($KnownCameraIP, 554)

        if ($task.Wait(2000) -and $client.Connected) {
            Write-Host "KNOWN CAMERA TCP: REACHABLE"
        }
        else {
            Write-Host "KNOWN CAMERA TCP: TIMEOUT"
        }
    }
    catch {
        Write-Host "KNOWN CAMERA TCP: UNREACHABLE"
    }
    finally {
        $client.Dispose()
    }
}

$neighbors = @(Get-Neighbors)

$knownCamera = @(
    $neighbors | Where-Object {
        $_.LinkLayerAddress -eq $CameraMAC
    }
)

if ($Discover -and $knownCamera.Count -ne 1) {
    if ($prefix -ne 24) {
        throw "Active discovery currently supports /24 networks only"
    }

    $base = $ip.Substring(0, $ip.LastIndexOf("."))
    $pending = @()

    Write-Host "Discovering devices on $base.0/24"

    foreach ($i in 1..254) {
        $target = "$base.$i"

        if ($target -eq $ip) {
            continue
        }

        $ping = New-Object System.Net.NetworkInformation.Ping

        try {
            $task = $ping.SendPingAsync($target, 500)

            $pending += [PSCustomObject]@{
                Ping = $ping
                Task = $task
            }
        }
        catch {
            $ping.Dispose()
        }

        if ($pending.Count -ge 24) {
            foreach ($entry in $pending) {
                try {
                    $null = $entry.Task.GetAwaiter().GetResult()
                }
                catch {}
                finally {
                    $entry.Ping.Dispose()
                }
            }

            $pending = @()
        }
    }

    foreach ($entry in $pending) {
        try {
            $null = $entry.Task.GetAwaiter().GetResult()
        }
        catch {}
        finally {
            $entry.Ping.Dispose()
        }
    }

    $neighbors = @(Get-Neighbors)
}

$encoding = [System.Text.UTF8Encoding]::new($false)

$network = @{
    ssid = "SMART_GATE_AI"
    windows_ip = $ip
    prefix = $prefix
    subnet = "$ip/$prefix"
    camera_mac = $CameraMAC
    exported_at = [DateTime]::UtcNow.ToString("o")
}

[System.IO.File]::WriteAllText(
    "$Folder\network.json",
    (ConvertTo-Json -InputObject $network -Depth 3),
    $encoding
)

[System.IO.File]::WriteAllText(
    "$Folder\neighbors.json",
    (ConvertTo-Json -InputObject $neighbors -Depth 3),
    $encoding
)

$camera = @(
    $neighbors | Where-Object {
        $_.LinkLayerAddress -eq $CameraMAC
    }
)

Write-Host "WINDOWS IP: $ip"
Write-Host "PREFIX: $prefix"
Write-Host "NEIGHBORS: $($neighbors.Count)"

if ($camera.Count -eq 1) {
    Write-Host "CAMERA FOUND: $($camera[0].IPAddress)"
}
else {
    Write-Host "CAMERA MATCH COUNT: $($camera.Count)"
}

Write-Host "NETWORK EXPORT: PASS"
