# bb_common.ps1 (Claude, 10.11.2026) - общие функции стенда. Подключается через ". lib\bb_common.ps1". Сама ничего не запускает и к дрону не подключается.
# Все обращения к дрону идут только из .cmd, которые запускает владелец двойным щелчком (правило 2).
# dron3 (23.11.2026, ЗАГОТОВКА для третьего дрона): имя и адрес дрона - ОДНА строка «TARGET=bumblebee-<4 знака MAC> <IPv4>» в target.conf рядом с папкой lib
#   (в наборе или пакете). Этот файл читает и проверяет её при подключении, до всего остального (BB-ReadTarget в конце файла): заготовка «bumblebee-XXXX» -
#   СТОП «имя третьего дрона ещё не задано»; bumblebee-20ec, bumblebee-2503 и их адреса (192.0.2.26, 192.0.2.72) - СТОП; плохая строка - СТОП (код 4).
#   Иначе $BB_DroneName = имя, $BB_DroneHost = lb@<IPv4>. Скрипты Pi несут метку __BB_TARGET_HOST__ в строке проверки имени (первая команда);
#   BB-RemoteCommand подставляет имя из target.conf (BB-PutTargetHost) и не отправляет скрипт без ровно одной такой строки.
$script:BB_ExpectPc = 'DESKTOP-PC'
$script:BB_DroneHost = ''   # dron3: только из target.conf (конец файла)
$script:BB_DroneName = ''
$script:BB_TargetFile = Join-Path (Split-Path -Parent $PSScriptRoot) 'target.conf'
$script:BB_SshOpts = '-n -T -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3'

function BB-Stop([string]$msg, [int]$code) {
    Write-Host ''
    Write-Host ('  СТОП: ' + $msg + '  ') -ForegroundColor White -BackgroundColor DarkRed
    exit $code
}
function BB-AssertPc {
    if ($env:COMPUTERNAME -ne $script:BB_ExpectPc) { BB-Stop ('это не тот компьютер (' + $env:COMPUTERNAME + '), нужен ' + $script:BB_ExpectPc + '. Ничего не сделано.') 4 }
    BB-AssertTarget   # dron3: цель из target.conf - сразу после проверки ПК, до всего остального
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
function BB-SafeLabel([string]$s, [string]$what) {
    if ($s -notmatch '^[A-Za-z0-9_-]{1,40}$') { BB-Stop ($what + ' может содержать только латинские буквы, цифры, _ и - (до 40 знаков): «' + $s + '»') 4 }
    return $s
}
function BB-FindSsh {
    BB-AssertTarget   # dron3: без годной цели ssh не ищется
    $s = Get-Command ssh -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $s) { BB-Stop 'ssh не найден на этом ПК' 4 }
    Write-Host ('ssh: ' + $s.Source)
    return $s
}
function BB-RunSsh($ssh, [string]$argLine, [string]$outPath, [string]$errPath, [int]$timeoutSec) {
    $p = Start-Process -FilePath $ssh.Source -ArgumentList $argLine -NoNewWindow -PassThru -RedirectStandardOutput $outPath -RedirectStandardError $errPath
    $null = $p.Handle   # без этого ExitCode после WaitForExit(ms) бывает пустым
    if (-not $p.WaitForExit($timeoutSec * 1000)) { try { Stop-Process -Id $p.Id -Force } catch { }; return -999 }
    $p.WaitForExit()
    return [int]$p.ExitCode
}
# Проверка, что на связи именно дрон из target.conf ($BB_DroneName). Ничего не меняет.
function BB-TestDrone($ssh) {
    BB-AssertTarget
    $to = [IO.Path]::GetTempFileName(); $te = [IO.Path]::GetTempFileName()
    try {
        Write-Host ('Проверяю, что на связи именно ' + $script:BB_DroneName + ' ...')
        $rc = BB-RunSsh $ssh ($script:BB_SshOpts + ' ' + $script:BB_DroneHost + ' "test $(hostname) = ' + $script:BB_DroneName + ' && echo HOST_OK"') $to $te 30
        $o = Get-Content -LiteralPath $to -Raw -ErrorAction SilentlyContinue
        $e = Get-Content -LiteralPath $te -Raw -ErrorAction SilentlyContinue
        if ($rc -ne 0 -or $o -notmatch 'HOST_OK') { BB-Stop ('дрон не ответил или это не ' + $script:BB_DroneName + ' (код ' + $rc + '). Ничего не прочитано. ' + $e) 4 }
    }
    finally { Remove-Item -LiteralPath $to, $te -ErrorAction SilentlyContinue }
}
# Скрипт Pi идёт внутри команды ssh (base64), файлов на Pi не создаётся. Аргументы только из безопасных знаков.
function BB-RemoteCommand([string]$shPath, [string[]]$scriptArgs) {
    $txt = ([IO.File]::ReadAllText($shPath)) -replace "`r`n", "`n"
    $txt = BB-PutTargetHost $txt (Split-Path $shPath -Leaf)   # dron3: имя дрона из target.conf - в строку проверки имени (первая команда скрипта Pi)
    $b64 = [Convert]::ToBase64String((New-Object Text.UTF8Encoding($false)).GetBytes($txt))
    $argTxt = ''
    foreach ($a in $scriptArgs) {
        if ($a -notmatch '^[A-Za-z0-9_.-]{1,60}$') { BB-Stop ('недопустимый аргумент для Pi: «' + $a + '»') 4 }
        $argTxt += ' ' + $a
    }
    return 'bash -c \"$(echo ' + $b64 + ' | base64 -d)\" _' + $argTxt
}
# Из сырого вывода достаёт строки "SUMMARY ключ значение" и "META ...".
function BB-PickLines([string]$raw, [string]$prefix) {
    return @($raw -split "`r?`n" | Where-Object { $_.StartsWith($prefix + ' ') })
}
function BB-Utf8NoBom { return (New-Object Text.UTF8Encoding($false)) }

# ---------- dron3 (23.11.2026, заготовка): цель - одна строка target.conf ----------
# Строка проверки имени в скриптах Pi набора (первая команда каждого скрипта Pi). Метку __BB_TARGET_HOST__ подставляет ПК именем из target.conf.
# Сначала сам Pi отказывает на bumblebee-20ec и bumblebee-2503 (даже если ПК подставил бы их имя), потом сверяет имя с подставленным.
$script:BB_HostLineKit = 'case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }'
$script:BB_KnownOther = [ordered]@{ 'bumblebee-20ec' = '192.0.2.26'; 'bumblebee-2503' = '192.0.2.72' }
# Читает target.conf. Ответ @{ Ok; Why; Name; Ip }. Ничего не меняет и к дрону не подключается.
function BB-ReadTarget([string]$file) {
    $r = @{ Ok = $false; Why = ''; Name = ''; Ip = '' }
    if (-not (Test-Path -LiteralPath $file)) { $r.Why = ('нет файла цели ' + $file + ' (в нём одна строка TARGET=<имя> <адрес>). Ничего не сделано.'); return $r }
    $rows = @([IO.File]::ReadAllLines($file) | ForEach-Object { $_.TrimStart([char]0xFEFF) } | Where-Object { $_.Trim() -ne '' -and -not $_.TrimStart().StartsWith('#') })
    if ($rows.Count -ne 1) { $r.Why = ('в ' + $file + ' должна быть ровно одна строка TARGET=<имя> <адрес> (не считая строк с #), а их ' + $rows.Count + '. Ничего не сделано.'); return $r }
    $t = [string]$rows[0]
    if ($t.Contains('XXX')) { $r.Why = ('имя третьего дрона ещё не задано: в ' + $file + ' заготовка «' + $t + '». Как подставить имя и адрес - README. Ничего не сделано.'); return $r }
    $o = '(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
    $m = [regex]::Match($t, ('^TARGET=(bumblebee-[0-9a-f]{4}) (' + $o + '\.' + $o + '\.' + $o + '\.' + $o + ')$'))
    if (-not $m.Success) { $r.Why = ('строка цели не «TARGET=bumblebee-<4 знака MAC: 0-9, a-f> <IPv4>» (один пробел, без лишних знаков): «' + $t + '». Ничего не сделано.'); return $r }
    $n = $m.Groups[1].Value; $ip = $m.Groups[2].Value
    if ($script:BB_KnownOther.Contains($n)) { $r.Why = ($n + ' - это не третий дрон: набор и пакет - только для третьего. Ничего не сделано.'); return $r }
    foreach ($k in $script:BB_KnownOther.Keys) { if ($script:BB_KnownOther[$k] -eq $ip) { $r.Why = ('адрес ' + $ip + ' - у ' + $k + ', не у третьего дрона. Ничего не сделано.'); return $r } }
    $r.Ok = $true; $r.Name = $n; $r.Ip = $ip; return $r
}
# Подставляет имя из target.conf в скрипт Pi набора. Без ровно одной строки проверки имени ($BB_HostLineKit, метка ровно 2 раза) - СТОП: такой скрипт не отправляется.
function BB-PutTargetHost([string]$txt, [string]$what) {
    if ($script:BB_DroneName -cnotmatch '^bumblebee-[0-9a-f]{4}$' -or $script:BB_KnownOther.Contains($script:BB_DroneName)) { BB-Stop ('имя дрона не задано или не третьего дрона: «' + $script:BB_DroneName + '». Ничего не сделано.') 4 }
    $n = @(($txt -split "`n") | Where-Object { $_ -ceq $script:BB_HostLineKit }).Count
    $k = ([regex]::Matches($txt, '__BB_TARGET_HOST__')).Count
    if ($n -ne 1 -or $k -ne 2) { BB-Stop ('в скрипте для Pi ' + $what + ' нет ровно одной строки проверки имени с __BB_TARGET_HOST__ (строк ' + $n + ', меток ' + $k + '): такой скрипт на Pi не отправляю. Ничего не сделано.') 4 }
    return $txt.Replace('__BB_TARGET_HOST__', $script:BB_DroneName)
}
# СТОП из-за цели - в BB-AssertTarget (её зовут BB-AssertPc, BB-FindSsh, BB-TestDrone): exit при подключении lib закончил бы только сам lib, а не скрипт.
function BB-AssertTarget { if (-not $script:BB_Target.Ok) { BB-Stop $script:BB_Target.Why 4 } }
$script:BB_Target = BB-ReadTarget $script:BB_TargetFile
if ($script:BB_Target.Ok) { $script:BB_DroneName = $script:BB_Target.Name; $script:BB_DroneHost = 'lb@' + $script:BB_Target.Ip }
