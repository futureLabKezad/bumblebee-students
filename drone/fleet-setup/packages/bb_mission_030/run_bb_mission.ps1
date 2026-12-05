# run_bb_mission.ps1 (Claude, чат GCS, 23.11.2026, пакет drone_pkg_bb_mission_20261123) - сервер заданий bb_mission 0.3.0 для ТРЕТЬЕГО дрона bumblebee-e6b1 (24.11.2026: перенацелен с пакета для 2503, отличия - только цель).
# Claude его к дрону не запускает: двойной щелчок владельца по 60_ (check, ТОЛЬКО ЧТЕНИЕ), 61_ (install, МЕНЯЕТ ДРОН) или 62_ (rollback, МЕНЯЕТ ДРОН).
# Режим generate к дрону не обращается: только пишет в out\ скрипты, которые ушли бы на Pi (для проверки и тестов на ПК).
# В любом режиме сначала: весь пакет (пускачи, lib\, pi\, payload\, тесты) равен SHA256SUMS.txt, файлов вне списка нет, файлы payload\ равны payload\MANIFEST.
# Перед любым обращением к дрону (check, install, rollback): gates\BB_MISSION_PACKAGE.txt называет sha256 файла SHA256SUMS.txt (пишет чат 1 после проверки).
# check:    шлёт pi\bbm_check.sh (с таблицей sha256 пакета) через stdin ssh («bash -s»). Файлы и службы дрона не меняются.
# install:  1) сверка (не стоит ли уже); 2) pi\bbm_stage.sh через stdin: проверки и файлы пакета в НОВУЮ папку ~/bb_stage/bb_mission_<метка>;
#           3) в этом окне, с паролем sudo владельца: bash ~/bb_stage/.../bbm_install.sh -> bbm_root_install.sh (/opt/bb_mission, 3 файла служб, запуск); 4) сверка.
#           Нужен gates\BB_MISSION_APPROVED.txt (пишет чат 1 после «да» владельца и независимой проверки): sha256 файла payload\MANIFEST и sha256 файла SHA256SUMS.txt.
# rollback: 1) сверка; 2) в этом окне, с паролем sudo: pi\bbm_rollback.sh (службы выключить, файлы ПЕРЕНЕСТИ в /var/backups/bb_mission_rollback_<метка>); 3) сверка.
# Дрон ищется по MAC 2C-CF-67-D7-E6-B1; к адресам 20EC и 2503 пускач не обращается никак (ни ping, ни ssh); имя и MAC проверяет ещё и каждый скрипт на Pi.
# Журнал: out\bb_mission_<режим>_<метка>.log и файлы рядом. Ничего не перезаписывается. Решения (итог, разрешение) - функции lib\bb_mission_verdicts.ps1.
# Коды выхода: 0 сделано и сверено; 3 уже стоит то же (install) / не стоит (rollback) - ничего не сделано; 4 отказ до изменений;
#              5 установка не удалась и всё возвращено; 6 итог неизвестен или сделано не до конца (СТОП, сказать Claude); 7 стоит, но песочница не прошла проверку.
param(
    [Parameter(Mandatory = $true)][ValidateSet('check', 'install', 'rollback', 'generate')][string]$Mode,
    [string]$SafetyConfirmed = ''
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here 'lib\bb_common_e6b1.ps1')
. (Join-Path $here 'lib\bb_mission_verdicts.ps1')
BB-AssertPc
$outDir = BB-OutDir $here
if ($Mode -eq 'install' -and $SafetyConfirmed -ne 'STOIT-MISSION') { BB-Stop 'нет подтверждений (дрон стоит, не взведён, винты сняты; ставить сервер заданий). Запускайте только через 61_ustanovka_bb_mission.cmd.' 4 }
if ($Mode -eq 'rollback' -and $SafetyConfirmed -ne 'STOIT-OTKAT') { BB-Stop 'нет подтверждений (дрон стоит, не взведён, винты сняты; откат). Запускайте только через 62_otkat_bb_mission.cmd.' 4 }
$stamp = (Get-Date).ToString('yyyyMMdd_HHmmss')
$name = 'bb_mission_' + $Mode + '_' + $stamp
$log = BB-NewOutFile $outDir ($name + '.log')
function Say([string]$s) { Write-Host $s; Add-Content -LiteralPath $log -Value $s -Encoding UTF8 }
function Fail([string]$s, [int]$code) { Add-Content -LiteralPath $log -Value ('СТОП (код ' + $code + '): ' + $s) -Encoding UTF8; BB-Stop $s $code }
function Verdict([string]$kind) { Add-Content -LiteralPath $log -Value ('# VERDICT ' + $kind) -Encoding UTF8 }
Say ((Get-Date).ToString('s') + ' ' + $name + ' (пакет drone_pkg_bb_mission_030_e6b1_20261130, bb_mission 0.3.0, дрон ' + $script:BB_DroneName + '), ПК ' + $env:COMPUTERNAME)

# ---- пакет целиком: каждый файл как в SHA256SUMS.txt (в нём и этот скрипт, и скрипты Pi) ----
$sumsBad = BBM-SumsProblems $here
if ($sumsBad.Count -gt 0) { Fail ('пакет не равен SHA256SUMS.txt: ' + (($sumsBad | Select-Object -First 6) -join '; ') + '. Ничего не сделано.') 4 }
$sumsSha = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $here 'SHA256SUMS.txt')).Hash.ToLower()
Say ('Пакет равен SHA256SUMS.txt. sha256 этого файла: ' + $sumsSha)

# ---- файлы для дрона: каждый файл payload\ ровно как в payload\MANIFEST, лишних нет ----
$payload = Join-Path $here 'payload'
$manifestPath = Join-Path $payload 'MANIFEST'
if (-not (Test-Path -LiteralPath $manifestPath)) { Fail ('нет файла ' + $manifestPath) 4 }
$manifestBytes = [IO.File]::ReadAllBytes($manifestPath)
if ($manifestBytes -contains 13) { Fail 'в payload\MANIFEST есть CR: файл испорчен. Ничего не сделано.' 4 }
$want = (Get-FileHash -Algorithm SHA256 -LiteralPath $manifestPath).Hash.ToLower()
$manifestText = [Text.Encoding]::ASCII.GetString($manifestBytes)
$rows = New-Object Collections.Generic.List[object]
foreach ($l in ($manifestText -split "`n")) {
    if ($l -eq '') { continue }
    $m = [regex]::Match($l, '^([0-9a-f]{64})  ([A-Za-z0-9_@./-]+)$')
    if (-not $m.Success -or $m.Groups[2].Value.Contains('..') -or $m.Groups[2].Value.StartsWith('/')) { Fail ('плохая строка в payload\MANIFEST: «' + $l + '». Ничего не сделано.') 4 }
    $rows.Add(@{ sha = $m.Groups[1].Value; rel = $m.Groups[2].Value })
}
if ($rows.Count -lt 10) { Fail 'в payload\MANIFEST слишком мало строк. Ничего не сделано.' 4 }
foreach ($r in $rows) {
    $p = Join-Path $payload ($r.rel -replace '/', '\')
    if (-not (Test-Path -LiteralPath $p)) { Fail ('нет файла пакета payload\' + $r.rel + '. Ничего не сделано.') 4 }
    $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
    if ($got -ne $r.sha) { Fail ('файл пакета payload\' + $r.rel + ' изменён: sha256 ' + $got + ', в MANIFEST ' + $r.sha + '. Ничего не сделано.') 4 }
}
$onDisk = @(Get-ChildItem -LiteralPath $payload -Recurse -File | ForEach-Object { $_.FullName.Substring($payload.Length + 1) -replace '\\', '/' } | Where-Object { $_ -ne 'MANIFEST' })
$known = @($rows | ForEach-Object { $_.rel })
$stray = @($onDisk | Where-Object { $known -cnotcontains $_ })
if ($stray.Count -gt 0) { Fail ('в payload\ есть файлы, которых нет в MANIFEST: ' + ($stray -join ', ') + '. Ничего не сделано.') 4 }
Say ('Файлы для дрона равны payload\MANIFEST: ' + $rows.Count + ' файлов. sha256 MANIFEST: ' + $want)

# ---- скрипты для Pi ----
function Fill([string]$tplRel, [hashtable]$marks) {
    $tpl = Join-Path $here $tplRel
    if (-not (Test-Path -LiteralPath $tpl)) { Fail ('нет файла ' + $tpl) 4 }
    $text = ([IO.File]::ReadAllText($tpl)) -replace "`r`n", "`n"
    foreach ($mk in $marks.Keys) {
        if (([regex]::Matches($text, '(?m)^' + [regex]::Escape($mk) + '\n')).Count -ne 1) { Fail ('в ' + $tplRel + ' нет ровно одной строки ' + $mk) 4 }
        $text = $text.Replace($mk + "`n", $marks[$mk] + "`n")
    }
    if ($text -match '(?m)^#@@') { Fail ('в ' + $tplRel + ' осталась незаполненная метка') 4 }
    return $text
}
function WriteGen([string]$suffix, [string]$text) {
    $p = BB-NewOutFile $outDir ($name + $suffix)
    [IO.File]::WriteAllText($p, $text, (BB-Utf8NoBom))
    return $p
}
$table = (($rows | ForEach-Object { $_.sha + '  ' + $_.rel }) -join "`n")
$checkText = Fill 'pi\bbm_check.sh' @{ '#@@WANT@@' = ('WANT=' + $want); '#@@TABLE@@' = $table }
$genCheck = WriteGen '.check.generated.sh' $checkText
$genStage = $null
if ($Mode -eq 'install' -or $Mode -eq 'generate') {
    $files = New-Object Text.StringBuilder
    $all = New-Object Collections.Generic.List[object]
    foreach ($r in $rows) { $all.Add($r) }
    $all.Add(@{ sha = $want; rel = 'MANIFEST' })
    foreach ($r in $all) {
        $bytes = [IO.File]::ReadAllBytes((Join-Path $payload ($r.rel -replace '/', '\')))
        $b64 = ([Convert]::ToBase64String($bytes, [Base64FormattingOptions]::InsertLineBreaks)) -replace "`r`n", "`n"
        [void]$files.Append("put '" + $r.rel + "' '" + $r.sha + "' << 'BBM_B64'`n" + $b64 + "`nBBM_B64`n")
    }
    $stageText = Fill 'pi\bbm_stage.sh' @{ '#@@STAMP@@' = ('STAMP=' + $stamp); '#@@WANT@@' = ('WANT=' + $want); '#@@FILES@@' = $files.ToString().TrimEnd("`n") }
    $genStage = WriteGen '.stage.generated.sh' $stageText
}
$rollbackText = ([IO.File]::ReadAllText((Join-Path $here 'pi\bbm_rollback.sh'))) -replace "`r`n", "`n"
if ($rollbackText.Length -gt 9000) { Fail 'pi\bbm_rollback.sh слишком велик для командной строки ssh' 4 }
if ($Mode -eq 'generate') {
    $genRb = WriteGen '.rollback.sh' $rollbackText
    Say ('Режим generate: к дрону не обращался. Скрипты: ' + $genCheck + ' ; ' + $genStage + ' ; ' + $genRb)
    Say ('STAMP=' + $stamp + ' WANT=' + $want)
    exit 0
}

# ---- закрепление пакета: нужно для ЛЮБОГО обращения к дрону (и сверки, и отката) ----
$pin = Join-Path $here 'gates\BB_MISSION_PACKAGE.txt'
if (-not (Test-Path -LiteralPath $pin)) { Fail 'нет файла gates\BB_MISSION_PACKAGE.txt. Его пишет чат 1 после независимой проверки пакета (см. gates\README.md). К дрону не обращался.' 4 }
$pinWhy = BBM-PinProblems ([IO.File]::ReadAllLines($pin, [Text.Encoding]::UTF8)) $sumsSha
if ($pinWhy.Count -gt 0) { Fail ('закрепление gates\BB_MISSION_PACKAGE.txt не годится: ' + ($pinWhy -join '; ') + '. К дрону не обращался.') 4 }
Say 'Пакет тот, что проверен и закреплён чатом 1 (gates\BB_MISSION_PACKAGE.txt).'

# ---- разрешение (только установка) ----
if ($Mode -eq 'install') {
    $gate = Join-Path $here 'gates\BB_MISSION_APPROVED.txt'
    if (-not (Test-Path -LiteralPath $gate)) { Fail 'нет разрешения gates\BB_MISSION_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку и независимой проверки пакета. Ничего не сделано.' 4 }
    $gateLines = [IO.File]::ReadAllLines($gate, [Text.Encoding]::UTF8)
    $why = BBM-GateProblems $gateLines $script:BB_DroneName $want $sumsSha
    if ($why.Count -gt 0) { Fail ('разрешение gates\BB_MISSION_APPROVED.txt не годится: ' + ($why -join '; ') + '. Ничего не сделано.') 4 }
    Say ('Разрешение принято: ' + (($gateLines | Where-Object { $_ -match '^(ДАТА|СЛОВА_ВЛАДЕЛЬЦА|НЕЗАВИСИМАЯ_ПРОВЕРКА)=' }) -join ' | '))
}

# ---- связь: именно bumblebee-e6b1 ----
$ssh = BB-FindSsh
Say ('Ищу третий дрон по MAC ' + $script:BB_DroneMac + ' (до 2 минут) ...')
$ip = BB-FindDroneE6b1 2
if (-not $ip) { Fail 'третий дрон не найден в сети за 2 минуты (включён? в сети лаборатории?). Ничего не сделано.' 4 }
if ($ip -eq $script:BB_Ip20EC -or $ip -eq $script:BB_Ip2503) { Fail 'найденный адрес - адрес 20EC или 2503. Ничего не сделано.' 4 }
$target = 'lb@' + $ip
$ho = BB-NewOutFile $outDir ($name + '.host.txt')
$he = BB-NewOutFile $outDir ($name + '.host.err.txt')
$hrc = BB-RunSsh $ssh ('-n ' + $script:BB_SshOpts + ' ' + $target + ' "test $(hostname) = ' + $script:BB_DroneName + ' && echo HOST_OK"') $null $ho $he 30
$hout = ''; if (Test-Path -LiteralPath $ho) { $hout = [IO.File]::ReadAllText($ho) }
if ($hrc -ne 0 -or $hout -notmatch 'HOST_OK') { Fail ('дрон по адресу ' + $ip + ' не ответил или это не ' + $script:BB_DroneName + ' (код ' + $hrc + '). Ничего не сделано. ' + (Get-Content -LiteralPath $he -Raw -ErrorAction SilentlyContinue)) 4 }
Say ('На связи ' + $script:BB_DroneName + ', адрес ' + $ip + '.')
# для шагов с паролем: окно нужно (-t), но оборванная связь не должна вешать его навсегда
$ttyOpts = '-t -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=6'

# ---- сверка (только чтение): запуск и показ ----
function RunCheck([string]$tag) {
    $o = BB-NewOutFile $outDir ($name + '.' + $tag + '.txt')
    $e = BB-NewOutFile $outDir ($name + '.' + $tag + '.err.txt')
    $rc = BB-RunSsh $ssh ($script:BB_SshOpts + ' ' + $target + ' "bash -s"') $genCheck $o $e 120
    $raw = ''; if (Test-Path -LiteralPath $o) { $raw = [IO.File]::ReadAllText($o) }
    Add-Content -LiteralPath $log -Value ('--- сверка «' + $tag + '», код ssh ' + $rc + ', вывод Pi: ' + $o) -Encoding UTF8
    foreach ($l in ($raw -split "`r?`n")) { if ($l.StartsWith('BBM_')) { Add-Content -LiteralPath $log -Value $l -Encoding UTF8 } }
    return (BBM-ParseCheck $raw $rc $want)
}
function ShowCheck($r) {
    $raw = $r.Raw
    $stateText = @{ 'not_installed' = 'НЕ СТОИТ'; 'installed_same' = 'СТОИТ, все файлы равны пакету'; 'installed_other_or_partial' = 'СТОИТ ДРУГОЕ или не всё (строки BBM_FILE в журнале)' }
    if ($r.State -eq '') { Say ('  Сверка не дошла до конца (код ssh ' + $r.Code + '). Подробности в журнале.'); return }
    Say ('  Сервер заданий на дроне: ' + $stateText[$r.State] + '.  Файлы: ' + (BBM-Line $raw 'BBM_FILES'))
    Say ('  Службы: ' + (BBM-Line $raw 'BBM_UNIT bb-mission.service') + ' | дверь песочницы: ' + (BBM-Line $raw 'BBM_UNIT bb-mission-student.socket'))
    Say ('  Порт 8766: ' + (BBM-Line $raw 'BBM_PORT_8766') + '.  Ответ сервера: ' + (BBM-Line $raw 'BBM_HTTP_MAP_STATUS'))
    Say ('  Песочница (строка последнего старта сервера, со временем): ' + (BBM-Line $raw 'BBM_SANDBOX'))
    Say ('  Дрон: взведён=' + (BBM-Line $raw 'BBM_ARMED') + '; система: ' + (BBM-Line $raw 'BBM_SYS'))
    $det = @([regex]::Matches($raw, '(?m)^BBM_DETECTOR (\S+) map_status_lines=(\d*)') | ForEach-Object { $_.Groups[1].Value.Substring(0, [Math]::Min(8, $_.Groups[1].Value.Length)) + ' (строк map_status: ' + $_.Groups[2].Value + ')' })
    Say ('  Детектор: ' + ($det -join ' ; ') + '.  Если строк map_status 0 - детектор без правки «карта на лету»: сервер ему карту не отправит и взлёта из приложения не будет (так и задумано).')
    Say ('  drone.py: ' + (BBM-Line $raw 'BBM_DRONE_PY'))
}

if ($Mode -eq 'check') {
    Say 'Сверка (только чтение, до минуты) ...'
    $r = RunCheck 'check'
    ShowCheck $r
    if ($r.State -eq '') { Verdict 'CHECK_FAILED'; Fail ('сверка не выполнена (код ssh ' + $r.Code + '). Файлы и службы дрона не менялись. Скажите Claude.') 4 }
    Verdict ('CHECK ' + $r.State)
    Say ('Готово (файлы и службы дрона не менялись). Журнал: ' + $log)
    exit 0
}

Say 'Шаг 1. Сверка до изменений (только чтение) ...'
$before = RunCheck 'before'
ShowCheck $before
if ($before.State -eq '') { Fail ('сверка не выполнена (код ssh ' + $before.Code + '). Ничего не сделано. Скажите Claude.') 4 }

if ($Mode -eq 'install') {
    if ($before.State -eq 'installed_same') { Verdict 'ALREADY'; Say ('Ничего не сделано: этот пакет уже стоит. Журнал: ' + $log); exit 3 }
    if ($before.State -ne 'not_installed') { Fail 'на дроне уже есть части сервера заданий (другая версия или не всё). Сначала 62_otkat_bb_mission.cmd. Ничего не сделано.' 4 }
    Say 'Шаг 2. Проверки и файлы пакета в новую папку ~/bb_stage на дроне (без sudo, около 10 секунд) ...'
    $so = BB-NewOutFile $outDir ($name + '.stage.txt')
    $se = BB-NewOutFile $outDir ($name + '.stage.err.txt')
    $src = BB-RunSsh $ssh ($script:BB_SshOpts + ' ' + $target + ' "bash -s"') $genStage $so $se 180
    $sraw = ''; if (Test-Path -LiteralPath $so) { $sraw = [IO.File]::ReadAllText($so) }
    foreach ($l in ($sraw -split "`r?`n")) { if ($l.StartsWith('BBM_')) { Say ('  ' + $l) } }
    if ($src -ne 0 -or $sraw -notmatch ('(?m)^BBM_STAGE_OK ' + $stamp + ' ' + $want + ' files=' + ($rows.Count + 1) + '\s*$')) {
        Verdict 'REFUSED_AT_STAGE'
        $extra = ''; if ($sraw -match '(?m)^BBM_BEGIN_CHANGES') { $extra = ' В домашней папке дрона осталась новая папка ~/bb_stage/bb_mission_' + $stamp + ': она ни на что не влияет.' }
        Fail ('шаг 2 не прошёл (код ssh ' + $src + ', строка BBM_STOP выше; 13 - не удалось убедиться, что дрон не взведён). Службы и /opt на дроне не менялись.' + $extra + ' Скажите Claude.') 4
    }
    Say 'Шаг 3. Установка. Сейчас дрон спросит пароль sudo - введите его в этом окне (символы не видны). Около минуты, окно не закрывать.'
    $cmd = 'bash /home/lb/bb_stage/bb_mission_' + $stamp + '/bbm_install.sh ' + $stamp + ' ' + $want
    $p = Start-Process -FilePath $ssh.Source -ArgumentList ($ttyOpts + ' ' + $target + ' "' + $cmd + '"') -NoNewWindow -Wait -PassThru
    $irc = [int]$p.ExitCode
    Say ('Код шага 3: ' + $irc)
    Say 'Шаг 4. Сверка после установки (только чтение) ...'
    Start-Sleep -Seconds 3
    $after = RunCheck 'after'
    ShowCheck $after
    $v = BBM-InstallVerdict $irc $after
    Verdict $v.Kind
    switch ($v.Kind) {
        'DONE' { Write-Host '  Готово: сервер заданий стоит и отвечает на порту 8766, файлы сверены, песочница прошла свою проверку при старте сервера.  ' -ForegroundColor Black -BackgroundColor Green; Say ('Дальше: скажите Claude. Откат - 62_otkat_bb_mission.cmd.') }
        'ALREADY' { Say 'Ничего не сделано: этот пакет уже стоит.' }
        'REFUSED_NOT_DISARMED' { Write-Host '  СТОП: не удалось убедиться, что дрон не взведён. Службы и /opt на дроне не менялись. Скажите Claude.  ' -ForegroundColor White -BackgroundColor DarkRed }
        'REFUSED_NO_SUDO' { Write-Host '  СТОП: пароль sudo не принят. Службы и /opt на дроне не менялись. Можно запустить 61 ещё раз.  ' -ForegroundColor White -BackgroundColor DarkRed }
        'REFUSED' { Write-Host '  СТОП: установка отказалась до изменений. Службы и /opt на дроне не менялись. Скажите Claude.  ' -ForegroundColor White -BackgroundColor DarkRed }
        'FAILED_AND_UNDONE' { Write-Host '  СТОП: установка не удалась, всё поставленное убрано в /var/backups/bb_mission_install_.../undone на дроне. Дрон как до установки. Скажите Claude.  ' -ForegroundColor White -BackgroundColor DarkRed }
        'INSTALLED_SANDBOX_NOT_OK' { Write-Host '  ВНИМАНИЕ: сервер стоит и отвечает, но песочница для программ НЕ прошла проверку. Взлёта из приложения не будет (сервер откажет). Скажите Claude. Откат - 62.  ' -ForegroundColor Black -BackgroundColor Yellow }
        default { Write-Host '  СТОП: итог установки неизвестен или она сделана не до конца. Ничего не запускать, скажите Claude. Вернуть всё: 62_otkat_bb_mission.cmd.  ' -ForegroundColor White -BackgroundColor Red }
    }
    Say ('Итог: ' + $v.Kind + '. Журнал: ' + $log)
    exit $v.Exit
}

# ---- rollback ----
if ($before.State -eq 'not_installed') { Verdict 'NOTHING_TO_ROLL_BACK'; Say ('Ничего не сделано: сервера заданий на дроне нет. Журнал: ' + $log); exit 3 }
Say 'Шаг 2. Откат. Сейчас дрон спросит пароль sudo - введите его в этом окне (символы не видны). До двух минут, окно не закрывать.'
$b64 = [Convert]::ToBase64String((BB-Utf8NoBom).GetBytes($rollbackText))
$remote = 'bash -c \"$(echo ' + $b64 + ' | base64 -d)\" _ ' + $stamp
$p = Start-Process -FilePath $ssh.Source -ArgumentList ($ttyOpts + ' ' + $target + ' "' + $remote + '"') -NoNewWindow -Wait -PassThru
$rrc = [int]$p.ExitCode
Say ('Код шага 2: ' + $rrc)
Say 'Шаг 3. Сверка после отката (только чтение) ...'
Start-Sleep -Seconds 2
$after = RunCheck 'after'
ShowCheck $after
$v = BBM-RollbackVerdict $rrc $before.State $after
Verdict $v.Kind
switch ($v.Kind) {
    'DONE' { Write-Host ('  Готово: сервер заданий снят. Файлы перенесены на дроне в /var/backups/bb_mission_rollback_' + $stamp + ', данные (карты, журналы) остались в /var/lib/bb_mission.  ') -ForegroundColor Black -BackgroundColor Green }
    'REFUSED' { Write-Host ('  СТОП: откат отказался до изменений (код ' + $rrc + ': 13 - не удалось убедиться, что дрон не взведён, для этого должен работать стек; 17 - пароль sudo не принят; 4 - отказ). На дроне ничего не менялось. Скажите Claude.  ') -ForegroundColor White -BackgroundColor DarkRed }
    default { Write-Host '  СТОП: итог отката неизвестен или он сделан не до конца. Скажите Claude.  ' -ForegroundColor White -BackgroundColor Red }
}
Say ('Итог: ' + $v.Kind + '. Журнал: ' + $log)
exit $v.Exit
