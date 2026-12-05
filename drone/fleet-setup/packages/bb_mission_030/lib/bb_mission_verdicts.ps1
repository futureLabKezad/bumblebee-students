# bb_mission_verdicts.ps1 (Claude, чат GCS, 23.11.2026) - решения пускача run_bb_mission.ps1 отдельными функциями БЕЗ обращений к дрону,
# чтобы их можно было проверить на ПК (tests\test_launcher_verdicts.ps1; замечание независимой проверки 23.11, m13).
# Ничего не запускает и никуда не подключается.

# Строка «<префикс> <значение>» из вывода Pi (первая).
function BBM-Line([string]$raw, [string]$prefix) {
    $m = [regex]::Match($raw, '(?m)^' + [regex]::Escape($prefix) + '(?: (.*))?\r?$')
    if ($m.Success) { return $m.Groups[1].Value.Trim() }
    return ''
}

# Итог сверки: состояние принимается, только если ssh вернул 0, сверка дошла до конца и назвала тот же MANIFEST.
function BBM-ParseCheck([string]$raw, [int]$rc, [string]$want) {
    $r = @{ Code = $rc; Raw = $raw; State = ''; Done = ($raw -match '(?m)^BBM_CHECK_DONE\s*$') }
    $states = [regex]::Matches($raw, '(?m)^BBM_STATE (\S+) manifest=([0-9a-f]{64})\s*$')
    if ($rc -eq 0 -and $r.Done -and $states.Count -eq 1 -and $states[0].Groups[2].Value -eq $want -and
        (@('not_installed', 'installed_same', 'installed_other_or_partial') -ccontains $states[0].Groups[1].Value)) { $r.State = $states[0].Groups[1].Value }
    return $r
}

function BBM-ServerOk([string]$raw) {
    return ((BBM-Line $raw 'BBM_UNIT bb-mission.service') -match '^active=active enabled=enabled$') -and
           ((BBM-Line $raw 'BBM_UNIT bb-mission-student.socket') -match '^active=active enabled=enabled$') -and
           ((BBM-Line $raw 'BBM_HTTP_MAP_STATUS').StartsWith('{'))
}
function BBM-SandboxOk([string]$raw) { return ((BBM-Line $raw 'BBM_SANDBOX') -match 'student sandbox: OK') }

# Разрешение на установку: список причин отказа (пусто = годится).
function BBM-GateProblems([string[]]$gateLines, [string]$droneName, [string]$want, [string]$sumsSha) {
    $g = @{}
    foreach ($l in $gateLines) { $t = $l.Trim(); if ($t -eq '' -or $t.StartsWith('#')) { continue }; $i = $t.IndexOf('='); if ($i -gt 0) { $g[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim() } }
    $why = @()
    if ($g['ШАГ'] -ne '61') { $why += 'ШАГ не 61' }
    if ($g['ДРОН'] -cne $droneName) { $why += ('ДРОН не ' + $droneName) }
    if ($g['MANIFEST_SHA256'] -cne $want) { $why += ('MANIFEST_SHA256 не ' + $want + ' (файлы для дрона изменились после разрешения или разрешение от другого пакета)') }
    if ($g['ПАКЕТ_SHA256SUMS'] -cne $sumsSha) { $why += ('ПАКЕТ_SHA256SUMS не ' + $sumsSha + ' (пакет изменился после разрешения: пускачи, скрипты Pi или тесты)') }
    if (-not $g['СЛОВА_ВЛАДЕЛЬЦА']) { $why += 'пустые СЛОВА_ВЛАДЕЛЬЦА' }
    if (-not $g['НЕЗАВИСИМАЯ_ПРОВЕРКА']) { $why += 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА' }
    if ($g['СОЗДАЛ'] -ne 'чат 1') { $why += 'СОЗДАЛ не «чат 1»' }
    return , $why
}

# Весь пакет равен SHA256SUMS.txt: список расхождений (пусто = равен). Файлы, которые идут на дрон или решают, что на него пойдёт, обязаны быть в списке.
function BBM-SumsProblems([string]$root) {
    $bad = @()
    $sums = Join-Path $root 'SHA256SUMS.txt'
    if (-not (Test-Path -LiteralPath $sums)) { return , @('нет файла SHA256SUMS.txt') }
    $listed = @{}
    foreach ($l in [IO.File]::ReadAllLines($sums, [Text.Encoding]::UTF8)) {
        if ($l -eq '') { continue }
        $m = [regex]::Match($l, '^([0-9a-f]{64})  (.+)$')
        if (-not $m.Success) { $bad += ('плохая строка: ' + $l); continue }
        $listed[$m.Groups[2].Value] = $m.Groups[1].Value
    }
    foreach ($rel in $listed.Keys) {
        $p = Join-Path $root ($rel -replace '/', '\')
        if (-not (Test-Path -LiteralPath $p)) { $bad += ('нет файла ' + $rel); continue }
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower() -ne $listed[$rel]) { $bad += ('изменён ' + $rel) }
    }
    # вторая проверка 23.11, n5: одно правило - в пакете нет файлов вне списка (кроме work\, out\, двух файлов разрешений и кэша Python)
    $free = @('SHA256SUMS.txt', 'gates/BB_MISSION_APPROVED.txt', 'gates/BB_MISSION_PACKAGE.txt')
    foreach ($f in (Get-ChildItem -LiteralPath $root -Recurse -File)) {
        $rel = $f.FullName.Substring($root.Length + 1) -replace '\\', '/'
        if ($rel.StartsWith('work/') -or $rel.StartsWith('out/') -or $rel -like '*/__pycache__/*' -or ($free -ccontains $rel)) { continue }
        if (-not $listed.ContainsKey($rel)) { $bad += ('нет в списке: ' + $rel) }
    }
    return , $bad
}

# Закрепление пакета (для любого обращения к дрону, и для 60, и для 62): чат 1 после независимой проверки называет sha256 файла SHA256SUMS.txt.
function BBM-PinProblems([string[]]$pinLines, [string]$sumsSha) {
    $g = @{}
    foreach ($l in $pinLines) { $t = $l.Trim(); if ($t -eq '' -or $t.StartsWith('#')) { continue }; $i = $t.IndexOf('='); if ($i -gt 0) { $g[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim() } }
    $why = @()
    if ($g['ПАКЕТ_SHA256SUMS'] -cne $sumsSha) { $why += ('ПАКЕТ_SHA256SUMS не ' + $sumsSha + ' (пакет изменился после проверки или закрепление от другого пакета)') }
    if (-not $g['НЕЗАВИСИМАЯ_ПРОВЕРКА']) { $why += 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА' }
    if ($g['СОЗДАЛ'] -ne 'чат 1') { $why += 'СОЗДАЛ не «чат 1»' }
    return , $why
}

# Итог установки. irc - код шага с sudo (0 готово; 3 уже стоит; 4 отказ; 5 не удалось и возвращено; 7 песочница; 13 не удалось убедиться, что не взведён; 17 пароль sudo).
function BBM-InstallVerdict([int]$irc, $after) {
    $serverOk = BBM-ServerOk $after.Raw
    $sandboxOk = BBM-SandboxOk $after.Raw
    if ($irc -eq 0 -and $after.State -eq 'installed_same' -and $serverOk -and $sandboxOk) { return @{ Exit = 0; Kind = 'DONE' } }
    if ($irc -eq 3 -and $after.State -eq 'installed_same') { return @{ Exit = 3; Kind = 'ALREADY' } }
    if ($irc -eq 13 -and $after.State -eq 'not_installed') { return @{ Exit = 4; Kind = 'REFUSED_NOT_DISARMED' } }
    if ($irc -eq 17 -and $after.State -eq 'not_installed') { return @{ Exit = 4; Kind = 'REFUSED_NO_SUDO' } }
    if ($irc -eq 4 -and $after.State -eq 'not_installed') { return @{ Exit = 4; Kind = 'REFUSED' } }
    if ($irc -eq 5 -and $after.State -eq 'not_installed') { return @{ Exit = 5; Kind = 'FAILED_AND_UNDONE' } }
    if (($irc -eq 7 -or $irc -eq 0) -and $after.State -eq 'installed_same' -and $serverOk -and -not $sandboxOk) { return @{ Exit = 7; Kind = 'INSTALLED_SANDBOX_NOT_OK' } }
    return @{ Exit = 6; Kind = 'PARTIAL_OR_UNKNOWN' }
}

# Итог отката. rrc: 0 готово; 4 отказ; 11 нечего откатывать; 13 не удалось убедиться, что не взведён; 17 пароль sudo.
function BBM-RollbackVerdict([int]$rrc, [string]$beforeState, $after) {
    $portFree = (BBM-Line $after.Raw 'BBM_PORT_8766') -eq 'listeners=0'
    if ($rrc -eq 0 -and $after.State -eq 'not_installed' -and $portFree) { return @{ Exit = 0; Kind = 'DONE' } }
    if ((@(4, 13, 17) -contains $rrc) -and $after.State -ne '' -and $after.State -eq $beforeState) { return @{ Exit = 4; Kind = 'REFUSED' } }
    return @{ Exit = 6; Kind = 'PARTIAL_OR_UNKNOWN' }
}
