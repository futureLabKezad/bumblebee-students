# bb_common_e6b1.ps1 (Claude, чат GCS, 23.11.2026; 24.11.2026 перенацелен на ТРЕТИЙ дрон, чат «Устойчивость позы jd2») - общие функции пускачей пакета bb_mission для ТРЕТЬЕГО дрона bumblebee-e6b1.
# Образец: lib\bb_common.ps1 наборов стенда и drone2_20261119\identity\run_identity_2503.ps1. Сама ничего не запускает и к дрону не подключается.
# Все обращения к дрону идут только из .cmd, которые запускает владелец двойным щелчком (правило 2).
$script:BB_ExpectPc = 'DESKTOP-PC'
$script:BB_DroneName = 'bumblebee-e6b1'
$script:BB_DroneMac = '2C-CF-67-D7-E6-B1'
$script:BB_DroneIpHint = '192.0.2.21'      # где он был 24.11; адрес может смениться, поэтому ищем по MAC
$script:BB_Ip20EC = '192.0.2.26'           # адрес первого дрона: не трогаем никогда
$script:BB_Ip2503 = '192.0.2.72'           # адрес второго дрона: не трогаем никогда
$script:BB_SshOpts = '-T -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3'

function BB-Stop([string]$msg, [int]$code) {
    Write-Host ''
    Write-Host ('  СТОП: ' + $msg + '  ') -ForegroundColor White -BackgroundColor DarkRed
    exit $code
}
function BB-AssertPc {
    if ($env:COMPUTERNAME -ne $script:BB_ExpectPc) { BB-Stop ('это не тот компьютер (' + $env:COMPUTERNAME + '), нужен ' + $script:BB_ExpectPc + '. Ничего не сделано.') 4 }
}
function BB-OutDir([string]$kitRoot) {
    $o = $env:BB_KIT_OUT
    if (-not $o) { $o = Join-Path $kitRoot 'out' }
    if (-not (Test-Path -LiteralPath $o)) { New-Item -ItemType Directory -Path $o | Out-Null }
    return $o
}
# Имя файла журнала: без перезаписи. Если файл уже есть, остановка.
function BB-NewOutFile([string]$dir, [string]$name) {
    $p = Join-Path $dir $name
    if (Test-Path -LiteralPath $p) { BB-Stop ('файл уже есть, не перезаписываю: ' + $p) 4 }
    return $p
}
function BB-FindSsh {
    $s = Get-Command ssh -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $s) { BB-Stop 'ssh не найден на этом ПК. Ничего не сделано.' 4 }
    return $s
}
function BB-Utf8NoBom { return (New-Object Text.UTF8Encoding($false)) }
function BB-RunSsh($ssh, [string]$argLine, [string]$stdinPath, [string]$outPath, [string]$errPath, [int]$timeoutSec) {
    if ($stdinPath) { $p = Start-Process -FilePath $ssh.Source -ArgumentList $argLine -NoNewWindow -PassThru -RedirectStandardInput $stdinPath -RedirectStandardOutput $outPath -RedirectStandardError $errPath }
    else { $p = Start-Process -FilePath $ssh.Source -ArgumentList $argLine -NoNewWindow -PassThru -RedirectStandardOutput $outPath -RedirectStandardError $errPath }
    $null = $p.Handle   # без этого ExitCode после WaitForExit(ms) бывает пустым
    if (-not $p.WaitForExit($timeoutSec * 1000)) { try { Stop-Process -Id $p.Id -Force } catch { }; return -999 }
    $p.WaitForExit()
    return [int]$p.ExitCode
}
# Ищет третий дрон по MAC (как пускач ключей 50/52): сначала прежний адрес, потом сеть 192.0.2.x БЕЗ адресов 20EC (.26) и 2503 (.72). Только ping и таблица соседей ПК.
function BB-FindDroneE6b1([int]$minutes) {
    $t0 = Get-Date
    $first = $true
    do {
        if ($first) { [void](New-Object Net.NetworkInformation.Ping).SendPingAsync($script:BB_DroneIpHint, 500); Start-Sleep -Seconds 1 }
        else { 1..254 | Where-Object { $_ -ne 26 -and $_ -ne 72 } | ForEach-Object { [void](New-Object Net.NetworkInformation.Ping).SendPingAsync("192.0.2.$_", 300) }; Start-Sleep -Seconds 4 }
        $first = $false
        $ns = @(Get-NetNeighbor -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.LinkLayerAddress -eq $script:BB_DroneMac -and $_.State -ne 'Unreachable' -and $_.IPAddress -like '192.0.2.*' })
        foreach ($n in $ns) {
            if ($n.IPAddress -eq $script:BB_Ip20EC -or $n.IPAddress -eq $script:BB_Ip2503) { Write-Host ('ВНИМАНИЕ: третий дрон получил адрес 20EC или 2503 (' + $n.IPAddress + ') - этот адрес не трогаю'); continue }
            $c = New-Object Net.Sockets.TcpClient
            try { if ($c.ConnectAsync($n.IPAddress, 22).Wait(1500)) { return $n.IPAddress } } catch { } finally { $c.Close() }
        }
        Start-Sleep -Seconds 3
    } while (((Get-Date) - $t0).TotalMinutes -lt $minutes)
    return $null
}
