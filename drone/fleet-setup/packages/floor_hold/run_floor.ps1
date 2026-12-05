# run_floor.ps1 (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126 - высота над полом по дальномеру, floor_hold Д7, на ТРЕТИЙ дрон; имя и адрес - строка TARGET в target.conf;
# по образцу run_v11m3.ps1 пакета drone_pkg_posefix_v11m3_e6b1_20261124). Claude его не запускает сам, кроме 70 и 73 (ТОЛЬКО ЧТЕНИЕ, по решению 24.11,
# и только через главный чат): двойной щелчок владельца по 70 (-Mode check), 71 (-Mode install), 72 (-Mode rollback) или 73 (-Mode node).
# check   : что стоит сейчас - sha 6 мест floor_hold, детектор и камера, службы, стек, оверлей, какой пакет bumblebee исполнится, резервы, bb_mission. На дроне ничего не меняется.
# install : 4 файла (drone.py, bumblebee.launch.py ×2, CMakeLists.txt) -> новые, floor_frame.py (×2) - новый файл. Только поверх ровно «до». Нужен gates\FLOOR_HOLD_E6B1_APPROVED.txt (пишет чат 1).
#           Резерв на Pi: ~/bb_backup/floor_hold_<метка>.
# rollback: возвращает 4 прежних файла из самого нового целого резерва, floor_frame.py переносит (mv) в ~/bb_backup/floor_hold_rollback_<метка>. Разрешение не нужно. Ничего не удаляет.
# node    : ТОЛЬКО ЧТЕНИЕ после установки и запуска службы: узел floor_frame, /floor_frame/status, TF, camera_fix.py r2m_cam и max_rate_hz второй камеры, sha файлов, пакет bumblebee. Дрон не взведён.
# Скрипт Pi (pi\floor_*.sh с подставленными таблицей и файлами) уходит на Pi через stdin ssh («bash -s»). Журнал: out\floor_<режим>_<метка>.log, вывод Pi: .txt, скрипт: .generated.sh.
# Ничего не перезаписывается. Коды выхода: 0 сделано и сверено (check: прочитано; node: все условия выполнены); 3 уже стоит то, что нужно; 4 отказ или ошибка до изменений;
# 5 (только node) прочитано, но условия не выполнены; 6 изменения начаты и не закончены или итог неизвестен (СТОП, сказать Claude).
# -GenerateOnly: только для тестов на ПК: делает всё до связи с дроном (проверки, разрешение, скрипт Pi в out\) и выходит с кодом 0 без ssh.
# -FromRaw <файл>: только для тестов на ПК: вместо ssh читает вывод Pi из файла (код ssh 0) и выносит вердикт; к дрону не подключается.
param(
    [Parameter(Mandatory = $true)][ValidateSet('check', 'install', 'rollback', 'node')][string]$Mode,
    [string]$SafetyConfirmed = '',
    [switch]$GenerateOnly,
    [string]$FromRaw = ''
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here 'lib\bb_common.ps1')
BB-AssertPc
$outDir = BB-OutDir $here
if ($Mode -eq 'install' -and $SafetyConfirmed -ne 'SERVICE-FLOOR') { BB-Stop 'нет подтверждений (служба остановлена, ставить floor_hold). Запускайте только через 71_ustanovka_floor_e6b1.cmd.' 4 }
if ($Mode -eq 'rollback' -and $SafetyConfirmed -ne 'SERVICE-OTKAT') { BB-Stop 'нет подтверждений (служба остановлена, откат). Запускайте только через 72_otkat_floor_e6b1.cmd.' 4 }
$TGT = BB-ReadTarget $script:BB_TargetFile
if (-not $TGT.Ok -or $script:BB_DroneName -cne $TGT.Name -or $script:BB_DroneHost -cne ('lb@' + $TGT.Ip)) { BB-Stop ('цель не из target.conf или не годится. ' + $TGT.Why) 4 }
if ($TGT.Name -cne 'bumblebee-e6b1' -or $TGT.Ip -cne '192.0.2.21') { BB-Stop ('этот пакет - только для bumblebee-e6b1 (192.0.2.21), в target.conf: ' + $TGT.Name + ' ' + $TGT.Ip + '. Ничего не сделано.') 4 }
$HOSTNAME_T = $TGT.Name
$stamp = (Get-Date).ToString('yyyyMMdd_HHmmss')
$name = 'floor_' + $Mode + '_' + $stamp
$log = BB-NewOutFile $outDir ($name + '.log')
function Say([string]$s) { Write-Host $s; Add-Content -LiteralPath $log -Value $s -Encoding UTF8 }
function Fail([string]$s, [int]$code) { Add-Content -LiteralPath $log -Value ('СТОП (код ' + $code + '): ' + $s) -Encoding UTF8; BB-Stop $s $code }
Say ((Get-Date).ToString('s') + ' ' + $name + ' (пакет drone_pkg_floor_hold_e6b1_20261126, третий дрон ' + $HOSTNAME_T + ' ' + $script:BB_DroneHost + ' из target.conf), ПК ' + $env:COMPUTERNAME)

# ---- таблица: ключ, путь от HOME, sha «до» (- = файла нет), sha «после», файл пакета, права нового файла (- = как у старого) ----
# ЕДИНСТВЕННОЕ место сумм в коде (копия для людей - gates\README.md). «До»: дрон e6b1, чтение 70 от 27.11 09:02: drone.py r2j, launch в ros2_ws/src - r2j (62be01db), launch в оверлее r2j - r2m_cam (5c867929: r2j + max_rate_hz у второй камеры; пакет r2m_cam ставит его только в оверлей), CMakeLists r2j. Launch «после»: в оверлее - r2m_cam + блок floor_frame; в src - launch образа floor_hold (r2j + блок).
$SHA = @{
    drone_old = 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c'; drone_new = '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738'
    launch_old = '5c867929421f7b5fa4d8f4a6d4816258afe7d0d9e196c04a612ee9a97b4ca483'; launch_new = '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36'
    lsrc_old = '62be01dbb13305bca321d538690252863dedadb8a376e65e54d9f6c15116bf15'; lsrc_new = '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06'
    floor_new = '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959'
    cmake_old = 'f4b45d19dd6a62d58490724fcafcfe56ee45bc1963838b671d17d333bf70d59a'; cmake_new = 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554'
}
$rows = @(
    @('dr', 'ros2_ws/src/bumblebee/examples/drone.py', $SHA.drone_old, $SHA.drone_new, 'drone', '-'),
    @('ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', $SHA.lsrc_old, $SHA.lsrc_new, 'launchsrc', '-'),
    @('li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', $SHA.launch_old, $SHA.launch_new, 'launch', '-'),
    @('fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', '-', $SHA.floor_new, 'floor', '755'),
    @('fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', '-', $SHA.floor_new, 'floor', '755'),
    @('cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', $SHA.cmake_old, $SHA.cmake_new, 'cmake', '-')
)
$pkgFiles = [ordered]@{ drone = @('files\drone.py', $SHA.drone_new); launch = @('files\bumblebee.launch.py', $SHA.launch_new); launchsrc = @('files\bumblebee.launch_src.py', $SHA.lsrc_new); floor = @('files\floor_frame.py', $SHA.floor_new); cmake = @('files\CMakeLists.txt', $SHA.cmake_new) }
$names = @{}
foreach ($k in 'drone_old', 'launch_old', 'lsrc_old', 'cmake_old') { $names[$SHA[$k]] = 'до (' + $k.Split('_')[0] + ')' }
foreach ($k in 'drone_new', 'launch_new', 'lsrc_new', 'floor_new', 'cmake_new') { $names[$SHA[$k]] = 'после (' + $k.Split('_')[0] + ')' }
function NameOf([string]$sha) { if ($names.ContainsKey($sha)) { return $names[$sha] }; return 'чужое' }
if ($Mode -in 'install', 'rollback') {
    foreach ($pk in $pkgFiles.Keys) {
        $pf = Join-Path $here $pkgFiles[$pk][0]
        if (-not (Test-Path -LiteralPath $pf)) { Fail ('нет файла пакета ' + $pf) 4 }
        $g = (Get-FileHash -Algorithm SHA256 -LiteralPath $pf).Hash.ToLower()
        if ($g -ne $pkgFiles[$pk][1]) { Fail ('файл пакета ' + $pkgFiles[$pk][0] + ' изменён: sha256 ' + $g + ', ждали ' + $pkgFiles[$pk][1] + '. Ничего не сделано.') 4 }
    }
    Say 'Пять файлов пакета (drone.py, bumblebee.launch.py, bumblebee.launch_src.py, floor_frame.py, CMakeLists.txt) совпали по sha256.'
}

$table = New-Object Collections.Generic.List[string]; $filesText = "`n"
if ($Mode -eq 'install') {
    # ---- разрешение ----
    $gate = Join-Path $here 'gates\FLOOR_HOLD_E6B1_APPROVED.txt'
    if (-not (Test-Path -LiteralPath $gate)) { Fail ('нет разрешения gates\FLOOR_HOLD_E6B1_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку floor_hold на ' + $HOSTNAME_T + ' и независимой проверки пакета (gates\README.md). Ничего не сделано.') 4 }
    $gl = @([IO.File]::ReadAllLines($gate, [Text.Encoding]::UTF8))
    $g = @{}; $dup = @()
    foreach ($l in $gl) { $t = $l.Trim(); if ($t -eq '' -or $t.StartsWith('#')) { continue }; $i = $t.IndexOf('='); if ($i -gt 0) { $k = $t.Substring(0, $i).Trim(); if ($g.ContainsKey($k)) { $dup += $k }; $g[$k] = $t.Substring($i + 1).Trim() } }
    $why = @()
    if ($dup.Count) { $why += ('ключи повторяются: ' + ($dup -join ', ')) }
    if ($g['ШАГ'] -cne '71') { $why += 'ШАГ не 71' }
    if ($g['HOST'] -cne $HOSTNAME_T) { $why += ('HOST не ' + $HOSTNAME_T) }
    if ($g['IP'] -cne $TGT.Ip) { $why += ('IP не ' + $TGT.Ip + ' (адрес из target.conf)') }
    if ($g['DRONE_PY_SHA256'] -cne $SHA.drone_new) { $why += ('DRONE_PY_SHA256 не ' + $SHA.drone_new) }
    if ($g['LAUNCH_SHA256'] -cne $SHA.launch_new) { $why += ('LAUNCH_SHA256 (launch оверлея) не ' + $SHA.launch_new) }
    if ($g['LAUNCH_SRC_SHA256'] -cne $SHA.lsrc_new) { $why += ('LAUNCH_SRC_SHA256 (launch в ros2_ws/src) не ' + $SHA.lsrc_new) }
    if ($g['FLOOR_FRAME_SHA256'] -cne $SHA.floor_new) { $why += ('FLOOR_FRAME_SHA256 не ' + $SHA.floor_new) }
    if ($g['CMAKELISTS_SHA256'] -cne $SHA.cmake_new) { $why += ('CMAKELISTS_SHA256 не ' + $SHA.cmake_new) }
    # Известные остатки Д7 принимает владелец: без его слов разрешения нет (ровно одна строка с этим текстом).
    $ACC = 'ПРИНЯТО ВЛАДЕЛЬЦЕМ: ЗАПАС ПО ДРЕЙФУ x1,3-1,4; ЗАЛИПАНИЕ БЛИЖЕ 2,2 СМ И СКАЧОК ДАЛЬНОСТИ НЕ ЛОВЯТСЯ; ПЕРВЫЕ ПОЛЁТЫ 60-90 С С ПИЛОТОМ НА ПУЛЬТЕ'
    $acRaw = @($gl | Where-Object { $_ -match '^\s*ОСТАТОК\s*=' })
    if ($acRaw.Count -ne 1 -or $acRaw[0] -cne ('ОСТАТОК=' + $ACC) -or $g['ОСТАТОК'] -cne $ACC) { $why += ('ОСТАТОК не ровно «' + $ACC + '» (одна строка, без лишних пробелов)') }
    if (-not $g['ИТОГ_GAZEBO']) { $why += 'пустой ИТОГ_GAZEBO' }
    if (-not $g['НЕЗАВИСИМАЯ_ПРОВЕРКА']) { $why += 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА' }
    if (-not $g['СЛОВА_ВЛАДЕЛЬЦА']) { $why += 'пустые СЛОВА_ВЛАДЕЛЬЦА' }
    if ($g['СОЗДАЛ'] -cne 'чат 1') { $why += 'СОЗДАЛ не «чат 1»' }
    if ($why.Count -gt 0) { Fail ('разрешение gates\FLOOR_HOLD_E6B1_APPROVED.txt не годится: ' + ($why -join '; ') + '. Ничего не сделано.') 4 }
    $warn = 'ВНИМАНИЕ: floor_hold ставится с принятыми остатками (запас по дрейфу x1,3-1,4; залипание ближе 2,2 см и скачок дальности не ловятся). Первые полёты 60-90 с, пилот на пульте.'
    Write-Host ''; Write-Host ('  ' + $warn + '  ') -ForegroundColor Black -BackgroundColor Yellow; Write-Host ''
    Add-Content -LiteralPath $log -Value $warn -Encoding UTF8
    Say ('Разрешение: ' + $g['ДАТА'] + '; дрон ' + $g['HOST'] + '; итог Gazebo: ' + $g['ИТОГ_GAZEBO'] + '; проверка: ' + $g['НЕЗАВИСИМАЯ_ПРОВЕРКА'] + '; слова владельца: ' + $g['СЛОВА_ВЛАДЕЛЬЦА'])
}
if ($Mode -in 'install', 'rollback') {
    foreach ($r in $rows) { $table.Add(($r -join ' ')) }
    if ($Mode -eq 'install') {
        $filesText = ''
        foreach ($pk in $pkgFiles.Keys) { $filesText += 'F_' + $pk + "='" + [Convert]::ToBase64String([IO.File]::ReadAllBytes((Join-Path $here $pkgFiles[$pk][0]))) + "'`n" }
    }
}

# ---- скрипт для Pi ----
$tplName = @{ check = 'pi\floor_check.sh'; install = 'pi\floor_install.sh'; rollback = 'pi\floor_rollback.sh'; node = 'pi\floor_node.sh' }[$Mode]
$tpl = Join-Path $here $tplName
if (-not (Test-Path -LiteralPath $tpl)) { Fail ('нет файла ' + $tpl) 4 }
$text = ([IO.File]::ReadAllText($tpl)) -replace "`r`n", "`n"
# имя из target.conf ПК подставляет в строку проверки имени (первая команда main скрипта Pi, метка - ровно 2 раза в ровно одной такой строке)
$hl = [regex]::Matches($text, '(?m)^case "\$\(hostname\)" in bumblebee-20ec\|bumblebee-2503\) stop "hostname \$\(hostname\) - это не третий дрон\. Ничего не (сделано|прочитано)\.";; esac; \[ "\$\(hostname\)" = "__BB_TARGET_HOST__" \] \|\| stop "hostname \$\(hostname\), нужен __BB_TARGET_HOST__\. Ничего не (сделано|прочитано)\."$')
if ($hl.Count -ne 1 -or ([regex]::Matches($text, '__BB_TARGET_HOST__')).Count -ne 2) { Fail ('в ' + $tplName + ' нет ровно одной строки проверки имени с меткой __BB_TARGET_HOST__: такой скрипт на Pi не отправляю. Ничего не сделано.') 4 }
$text = $text.Replace('__BB_TARGET_HOST__', $HOSTNAME_T)
if ($Mode -in 'install', 'rollback') {
    foreach ($mk in '#@@STAMP@@', '#@@TABLE@@', '#@@FILES@@') { if (([regex]::Matches($text, '(?m)^' + [regex]::Escape($mk) + '\n')).Count -ne 1) { Fail ('в ' + $tplName + ' нет ровно одной строки ' + $mk) 4 } }
    $text = $text.Replace("#@@STAMP@@`n", ('STAMP=' + $stamp + "`n")).Replace("#@@TABLE@@`n", (($table -join "`n") + "`n")).Replace("#@@FILES@@`n", $filesText)
}
$gen = BB-NewOutFile $outDir ($name + '.generated.sh')
[IO.File]::WriteAllText($gen, $text, (BB-Utf8NoBom))
Say ('Скрипт для Pi: ' + $gen + ' (sha256 ' + (Get-FileHash -Algorithm SHA256 -LiteralPath $gen).Hash.ToLower().Substring(0, 16) + '…)')
if ($GenerateOnly) { Say 'GenerateOnly: к дрону не подключаюсь (только тесты на ПК).'; exit 0 }
$rawFile = BB-NewOutFile $outDir ($name + '.txt')
$errFile = BB-NewOutFile $outDir ($name + '.err.txt')
if ($FromRaw) {
    if (-not (Test-Path -LiteralPath $FromRaw)) { Fail ('нет файла -FromRaw ' + $FromRaw) 4 }
    Say ('ТЕСТ НА ПК: вывод Pi читается из файла ' + $FromRaw + ', к дрону не подключаюсь.')
    $raw = [IO.File]::ReadAllText($FromRaw); $rc = 0; $err = ''; $rawFile = $FromRaw
} else {

# ---- связь: именно дрон из target.conf ----
$ssh = BB-FindSsh
$opts = '-T -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3'
$ho = BB-NewOutFile $outDir ($name + '.host.txt')
Say ('Проверяю, что на связи именно ' + $HOSTNAME_T + ' (' + $script:BB_DroneHost + ', только чтение) ...')
$hrc = BB-RunSsh $ssh ('-n ' + $opts + ' ' + $script:BB_DroneHost + ' "test $(hostname) = ' + $HOSTNAME_T + ' && echo HOST_OK"') $ho $errFile 30
$hout = ''; if (Test-Path -LiteralPath $ho) { $hout = [IO.File]::ReadAllText($ho) }
if ($hrc -ne 0 -or $hout -notmatch 'HOST_OK') { Fail ('дрон не ответил или это не ' + $HOSTNAME_T + ' (код ' + $hrc + '). Ничего не сделано. ' + (Get-Content -LiteralPath $errFile -Raw -ErrorAction SilentlyContinue)) 4 }
Say ('На связи ' + $HOSTNAME_T + '.')

# ---- запуск на Pi ----
$what = @{ check = 'Читаю, что стоит на дроне (только чтение)'; install = 'Ставлю floor_hold'; rollback = 'Возвращаю прежние файлы'; node = 'Читаю состояние узла floor_frame (только чтение)' }[$Mode]
Say ($what + ' (около 10-60 секунд, не больше 3 минут). Окно не закрывать.')
$p = Start-Process -FilePath $ssh.Source -ArgumentList ($opts + ' ' + $script:BB_DroneHost + ' "bash -s"') -NoNewWindow -PassThru -RedirectStandardInput $gen -RedirectStandardOutput $rawFile -RedirectStandardError ($errFile + '.run.txt')
$null = $p.Handle
if (-not $p.WaitForExit(180000)) { try { Stop-Process -Id $p.Id -Force } catch { }; $rc = -999 } else { $p.WaitForExit(); $rc = [int]$p.ExitCode }
$raw = ''; if (Test-Path -LiteralPath $rawFile) { $raw = [IO.File]::ReadAllText($rawFile) }
$err = ''; if (Test-Path -LiteralPath ($errFile + '.run.txt')) { $err = [IO.File]::ReadAllText($errFile + '.run.txt') }
}
foreach ($l in ($raw -split "`r?`n")) {
    if ($l -match '^(PF_|FF_|BB_FLOOR)') {
        $m = [regex]::Match($l, '(?:got=|^PF_FILE \S+ \S+ )([0-9a-f]{64})(?: |$)'); if ($m.Success) { $l = $l + '  (это ' + (NameOf $m.Groups[1].Value) + ')' }
        Say $l
    }
}
if ($err.Trim() -ne '') { Say ('stderr: ' + $err.Trim()) }
Say ('Код ssh: ' + $rc + '. Вывод Pi: ' + $rawFile)
Write-Host ''

function PfShaMap([string]$text) { $h = @{}; foreach ($m in [regex]::Matches($text, '(?m)^PF_FILE (\S+) \S+ ([0-9a-f]{64}|MISSING|SYMLINK)')) { $h[$m.Groups[1].Value] = $m.Groups[2].Value }; return $h }
function Verdict([hashtable]$sha, [string]$which) {
    # 'до' / 'после' / 'смесь' по 6 местам floor_hold
    $n = 0; foreach ($r in $rows) { $want = $(if ($which -eq 'old') { $r[2] } else { $r[3] }); $got = $sha[$r[0]]; if ($which -eq 'old' -and $r[2] -eq '-') { if ($got -eq 'MISSING') { $n++ } } elseif ($got -eq $want) { $n++ } }
    return ($n -eq $rows.Count)
}
if ($Mode -eq 'check') {
    if ($rc -ne 0 -or $raw -notmatch '(?m)^BB_FLOOR_CHECK_DONE') { Add-Content -LiteralPath $log -Value '# VERDICT REFUSED' -Encoding UTF8; Fail 'сверка не прочитана (нет BB_FLOOR_CHECK_DONE). На дроне ничего не менялось. Скажите Claude.' 4 }
    $sha = PfShaMap $raw
    $det = 'смесь или чужое'
    if (Verdict $sha 'old') { $det = 'ДО (прежние файлы, floor_frame.py нет)' } elseif (Verdict $sha 'new') { $det = 'ПОСЛЕ (floor_hold установлен)' }
    $svc = ([regex]::Match($raw, '(?m)^PF_SVC bumblebee (.*)$')).Groups[1].Value.Trim(); $stk = ([regex]::Match($raw, '(?m)^PF_STACK (.*)$')).Groups[1].Value.Trim()
    $pp = ([regex]::Match($raw, '(?m)^PF_PKGPREFIX (.*)$')).Groups[1].Value.Trim()
    $ppOk = ($pp -ceq '/home/lb/bench_ws/r2j/install/bumblebee')
    $sum = 'ИТОГ СВЕРКИ: floor_hold ' + $det + ', пакет bumblebee ' + $(if ($ppOk) { 'из оверлея r2j (так и надо)' } else { 'НЕ из оверлея r2j: ' + $pp }) + ', служба bumblebee ' + $(if ($svc) { $svc } else { 'нет ответа' }) + ', процессы стека: ' + $stk
    Add-Content -LiteralPath $log -Value '# VERDICT READ' -Encoding UTF8
    Write-Host ('  ' + $sum + '  ') -ForegroundColor Black -BackgroundColor Cyan
    Say $sum
    Say $(if ((Verdict $sha 'old') -and $ppOk) { 'Можно ставить floor_hold (71) - после «да» владельца и разрешения чата 1; службу перед этим останавливает владелец.' } elseif (Verdict $sha 'new') { 'floor_hold уже стоит. Состояние узла - 73 (служба должна быть запущена). Вернуть прежнее - 72.' } else { 'Состояние не «до» и не «после» или оверлей не тот: ставить нельзя. Скажите Claude.' })
    Say ('Журнал: ' + $log)
    exit 0
}
if ($Mode -eq 'node') {
    if ($rc -ne 0 -or $raw -notmatch '(?m)^BB_FLOOR_NODE_DONE') { Add-Content -LiteralPath $log -Value '# VERDICT REFUSED' -Encoding UTF8; Fail 'состояние узла не прочитано (нет BB_FLOOR_NODE_DONE: дрон мог оказаться взведённым, это не тот дрон или служба не запущена). На дроне ничего не менялось. Скажите Claude.' 4 }
    $bad = @()
    $ff = @{}; foreach ($m in [regex]::Matches($raw, '(?m)^FF_STATUS (\w+)=(.*)$')) { $ff[$m.Groups[1].Value] = $m.Groups[2].Value.Trim() }
    if ($ff['version'] -cne '"r2jv11m3fl3f"') { $bad += ('version ' + $ff['version'] + ', ждали "r2jv11m3fl3f"') }
    if ($ff['valid'] -cne 'true') { $bad += ('valid ' + $ff['valid'] + ' (reason ' + $ff['reason'] + ')') }
    if ($ff['ground'] -cne 'true') { $bad += ('ground ' + $ff['ground'] + ' (на земле, не взведён - должно быть true)') }
    if ($ff['land_now'] -cne 'false') { $bad += ('land_now ' + $ff['land_now']) }
    $fl = 0.0; if (-not ($ff.ContainsKey('floor') -and [double]::TryParse($ff['floor'], [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$fl) -and -not [double]::IsNaN($fl) -and -not [double]::IsInfinity($fl))) { $bad += ('floor не число: ' + $ff['floor']) }
    $hz = 0.0; if (-not ($ff.ContainsKey('rate_hz') -and [double]::TryParse($ff['rate_hz'], [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$hz) -and $hz -ge 8.0 -and $hz -le 12.0)) { $bad += ('rate_hz ' + $ff['rate_hz'] + ' (ждали 8-12)') }
    $shaN = PfShaMap $raw
    if ($shaN['dr'] -ne $SHA.drone_new) { $bad += 'drone.py не «после»' }
    if ($shaN['li'] -ne $SHA.launch_new) { $bad += 'launch в оверлее не «после»' }
    if ($shaN['fi'] -ne $SHA.floor_new) { $bad += 'floor_frame.py в оверлее не «после»' }
    if (([regex]::Match($raw, '(?m)^PF_PKGPREFIX (.*)$')).Groups[1].Value.Trim() -cne '/home/lb/bench_ws/r2j/install/bumblebee') { $bad += 'пакет bumblebee не из оверлея r2j' }
    if ($raw -notmatch '(?m)^PF_NODE (.* )?/floor_frame( |$)') { $bad += 'нет узла /floor_frame' }
    if ($raw -notmatch '(?m)^FF_TF ') { $bad += 'нет TF map -> floor' }
    if ($shaN['cf'] -ne 'e133481dd3c46bb49691bd40716a08b3e2418e3ab80acc7118569c7a8d74d7e1') { $bad += 'camera_fix.py оверлея не r2m_cam (e133481d): камеру кто-то менял' }
    if ($raw -notmatch '(?m)^FF_PARAM /second_camera/second_camera_fix max_rate_hz=.*5') { Say '  К СВЕДЕНИЮ (не отказ): max_rate_hz второй камеры не прочитан или не 5.0 (r2m_cam); сумма camera_fix.py проверена отдельно' }
    if ($raw -notmatch '(?m)^PF_SVC bumblebee active\s*$') { $bad += 'служба bumblebee не active' }
    foreach ($s in 'wifi-manager', 'notify-manager', 'led-default') { if ($raw -notmatch ('(?m)^PF_SVC ' + [regex]::Escape($s) + ' active\s*$')) { Say ('  К СВЕДЕНИЮ (не отказ): служба ' + $s + ' не active; для e6b1 «должна быть active» не доказано (на 20EC led-default не включён)') } }
    $tb = [regex]::Match($raw, 'traceback_lines=(\d+)'); if ($tb.Success -and [int]$tb.Groups[1].Value -gt 0) { Say ('  К СВЕДЕНИЮ (не отказ): в /tmp/bumblebee.log строк Traceback: ' + $tb.Groups[1].Value + ' - смотрит Claude по выводу Pi') }
    if ($bad.Count -eq 0) {
        Add-Content -LiteralPath $log -Value '# VERDICT READ OK' -Encoding UTF8
        Write-Host '  Узел floor_frame в порядке: все условия выполнены (версия, valid, ground, land_now=false, floor, rate_hz 8-12, файлы «после», пакет из оверлея, узел, TF, camera_fix r2m_cam, служба bumblebee).  ' -ForegroundColor Black -BackgroundColor Green
        Say ('Журнал: ' + $log); exit 0
    }
    Add-Content -LiteralPath $log -Value '# VERDICT READ CONDITIONS_NOT_MET' -Encoding UTF8
    Write-Host '  Прочитано, но не все условия выполнены (список ниже). Если установка свежая - откат 72, решает чат 1.  ' -ForegroundColor White -BackgroundColor DarkRed
    foreach ($b in $bad) { Say ('  НЕ ТАК: ' + $b) }
    Say ('Журнал: ' + $log); exit 5
}
$doneMark = $(if ($Mode -eq 'install') { 'BB_FLOOR_INSTALL_DONE' } else { 'BB_FLOOR_ROLLBACK_DONE' })
$alreadyMark = $(if ($Mode -eq 'install') { 'BB_FLOOR_ALREADY ' } else { 'BB_FLOOR_ALREADY_OLD' })
$state = [regex]::Match($raw, '(?m)^PF_STATE files=(\d+) ')
if ($rc -eq 0 -and $raw -match ('(?m)^' + $doneMark + ' ') -and $state.Success -and $state.Groups[1].Value -eq [string]$rows.Count -and ([regex]::Matches($raw, '(?m)^PF_CHECK .* OK\s*$')).Count -eq $rows.Count) {
    Add-Content -LiteralPath $log -Value '# VERDICT DONE' -Encoding UTF8
    if ($Mode -eq 'install') {
        Write-Host ('  Готово: floor_hold стоит на ' + $HOSTNAME_T + ', sha256 сверены (6 мест: заменены drone.py, launch ×2, CMakeLists.txt; добавлен floor_frame.py ×2).  ') -ForegroundColor Black -BackgroundColor Green
        Say 'Дальше (владелец): запустить службу bumblebee или перезагрузить дрон (дрон не взведён, винты сняты) - узлы и drone.py читаются только при старте. Потом 73 (только чтение). Скажите Claude.'
    } else {
        Write-Host ('  Готово: прежние файлы возвращены на ' + $HOSTNAME_T + ', sha256 сверены (6 мест; floor_frame.py перенесён в резерв отката).  ') -ForegroundColor Black -BackgroundColor Green
        Say 'Дальше (владелец): запустить службу или перезагрузить дрон. Потом 70 (только чтение): ожидается «ДО». Скажите Claude.'
    }
    Say ('Журнал: ' + $log)
    exit 0
}
if ($rc -eq 0 -and $raw -match ('(?m)^' + $alreadyMark)) {
    Add-Content -LiteralPath $log -Value '# VERDICT ALREADY' -Encoding UTF8
    Say ('Ничего не сделано: на дроне уже ' + $(if ($Mode -eq 'install') { 'floor_hold' } else { 'прежние файлы' }) + '. Журнал: ' + $log)
    exit 3
}
if ($raw -match '(?m)^BB_FLOOR_STOP' -and $raw -notmatch '(?m)^PF_BEGIN_REPLACE') {
    Add-Content -LiteralPath $log -Value '# VERDICT REFUSED' -Encoding UTF8
    Write-Host '  СТОП: Pi отказался (строка BB_FLOOR_STOP выше). Файлы на дроне не менялись. Скажите Claude.  ' -ForegroundColor White -BackgroundColor DarkRed
    Say ('Журнал: ' + $log)
    exit 4
}
Add-Content -LiteralPath $log -Value '# VERDICT PARTIAL_OR_UNKNOWN' -Encoding UTF8
Write-Host '  СТОП: изменения начаты и не закончены, или итог неизвестен (нет итоговой строки). Службу не запускать, дрон не включать в полёт. Скажите Claude.  ' -ForegroundColor White -BackgroundColor DarkRed
Say ('Вернуть прежние файлы можно 72_otkat_floor_e6b1.cmd (он сам сверяет каждый файл). Журнал: ' + $log)
exit 6
