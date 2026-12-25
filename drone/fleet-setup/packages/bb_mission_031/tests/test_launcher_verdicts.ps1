# PC only, no drone, no ssh: the launcher's decisions (lib\bb_mission_verdicts.ps1) on made-up outputs of the Pi.
# Independent review 23.11, m13: "the launcher's verdict and gate logic has no test".
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\test_launcher_verdicts.ps1      exit 0 = all passed
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'lib\bb_mission_verdicts.ps1')
$script:bad = 0
$script:n = 0
function Check([bool]$ok, [string]$what) { $script:n++; if ($ok) { Write-Host ('PASS  ' + $what) } else { Write-Host ('FAIL  ' + $what); $script:bad++ } }

$W = ('a' * 64)
function Raw([string]$state, [string]$server = 'active=active enabled=enabled', [string]$door = 'active=active enabled=enabled',
    [string]$http = '{"active": null}', [string]$sandbox = '2026-11-23 10:00:02 student sandbox: OK (another user, no network)', [string]$port = 'listeners=1', [string]$want = $W) {
    return (@("BBM_HOST bumblebee-e6b1", "BBM_UNIT bb-mission.service $server", "BBM_UNIT bb-mission-student.socket $door", "BBM_PORT_8766 $port",
            "BBM_HTTP_MAP_STATUS $http", "BBM_SANDBOX $sandbox", "BBM_STATE $state manifest=$want", "BBM_CHECK_DONE") -join "`n") + "`n"
}
function Parsed([string]$raw, [int]$rc = 0) { return (BBM-ParseCheck $raw $rc $W) }

# --- the check itself ---
Check ((Parsed (Raw 'installed_same')).State -eq 'installed_same') 'a complete check is believed'
Check ((Parsed (Raw 'installed_same') 255).State -eq '') 'ssh code not 0: state unknown'
Check ((Parsed ((Raw 'installed_same') -replace 'BBM_CHECK_DONE', '')).State -eq '') 'a check that did not reach its end: state unknown'
Check ((Parsed (Raw 'installed_same' -want ('b' * 64))).State -eq '') 'a check made for another MANIFEST: state unknown'
Check ((Parsed (Raw 'something_else')).State -eq '') 'an unknown state word: state unknown'
Check ((Parsed ((Raw 'not_installed') + "BBM_STATE installed_same manifest=$W`n")).State -eq '') 'two state lines: state unknown'
Check ((Parsed ("BBM_JOURNAL x BBM_STATE installed_same manifest=$W`n" + (Raw 'not_installed'))).State -eq 'not_installed') 'a state word inside another line does not count'
Check ((BBM-Line (Raw 'installed_same' -sandbox 'x') 'BBM_SANDBOX') -eq 'x') 'a line is read by its exact prefix'
Check ((BBM-Line "BBM_FILES_OK 20`nBBM_FILE absent /x`n" 'BBM_FILES') -eq '') 'BBM_FILES does not match BBM_FILES_OK or BBM_FILE'

# --- install ---
function Get-InstallVerdict([int]$irc, [string]$raw, [int]$rc = 0) { return (BBM-InstallVerdict $irc (Parsed $raw $rc)) }
Check ((Get-InstallVerdict 0 (Raw 'installed_same')).Kind -eq 'DONE') 'install: all good -> DONE (the only green)'
Check ((Get-InstallVerdict 0 (Raw 'installed_same')).Exit -eq 0) 'install: DONE exits 0'
foreach ($c in @(
        @{ n = 'server unit not active'; raw = (Raw 'installed_same' -server 'active=failed enabled=enabled') },
        @{ n = 'server unit not enabled'; raw = (Raw 'installed_same' -server 'active=active enabled=disabled') },
        @{ n = 'door not active'; raw = (Raw 'installed_same' -door 'active=inactive enabled=enabled') },
        @{ n = 'no HTTP answer'; raw = (Raw 'installed_same' -http 'no answer: URLError') },
        @{ n = 'files differ'; raw = (Raw 'installed_other_or_partial') },
        @{ n = 'not installed after all'; raw = (Raw 'not_installed') })) {
    $v = Get-InstallVerdict 0 $c.raw
    Check ($v.Kind -eq 'PARTIAL_OR_UNKNOWN' -and $v.Exit -eq 6) ('install: exit 0 on the Pi but ' + $c.n + ' -> unknown (6), never green')
}
Check ((Get-InstallVerdict 0 (Raw 'installed_same') 255).Kind -eq 'PARTIAL_OR_UNKNOWN') 'install: the check after did not run -> unknown'
Check ((Get-InstallVerdict 0 (Raw 'installed_same' -sandbox 'student sandbox: the sandbox runs as the same user')).Kind -eq 'INSTALLED_SANDBOX_NOT_OK') 'install: sandbox line not OK -> 7'
Check ((Get-InstallVerdict 7 (Raw 'installed_same' -sandbox '')).Exit -eq 7) 'install: no sandbox line -> 7'
Check ((Get-InstallVerdict 7 (Raw 'installed_same')).Kind -eq 'PARTIAL_OR_UNKNOWN') 'install: the Pi said 7 but the check shows OK -> unknown, not green'
Check ((Get-InstallVerdict 3 (Raw 'installed_same')).Kind -eq 'ALREADY') 'install: 3 + installed -> already'
Check ((Get-InstallVerdict 13 (Raw 'not_installed')).Kind -eq 'REFUSED_NOT_DISARMED') 'install: 13 + nothing there -> refused, not disarmed'
Check ((Get-InstallVerdict 17 (Raw 'not_installed')).Kind -eq 'REFUSED_NO_SUDO') 'install: 17 + nothing there -> refused, no sudo'
Check ((Get-InstallVerdict 4 (Raw 'not_installed')).Exit -eq 4) 'install: 4 + nothing there -> refused'
Check ((Get-InstallVerdict 5 (Raw 'not_installed')).Kind -eq 'FAILED_AND_UNDONE') 'install: 5 + nothing there -> failed and undone'
Check ((Get-InstallVerdict 5 (Raw 'installed_other_or_partial')).Exit -eq 6) 'install: 5 but something is there -> unknown'
Check ((Get-InstallVerdict 13 (Raw 'installed_other_or_partial')).Exit -eq 6) 'install: refused but something is there -> unknown'
Check ((Get-InstallVerdict 255 (Raw 'not_installed')).Exit -eq 6) 'install: ssh broke (255) -> unknown'
Check ((Get-InstallVerdict 6 (Raw 'installed_other_or_partial')).Exit -eq 6) 'install: undo incomplete -> unknown'

# --- rollback ---
function Get-RollbackVerdict([int]$rrc, [string]$before, [string]$raw, [int]$rc = 0) { return (BBM-RollbackVerdict $rrc $before (Parsed $raw $rc)) }
Check ((Get-RollbackVerdict 0 'installed_same' (Raw 'not_installed' -port 'listeners=0')).Kind -eq 'DONE') 'rollback: gone and the port is free -> DONE'
Check ((Get-RollbackVerdict 0 'installed_same' (Raw 'not_installed' -port 'listeners=1')).Exit -eq 6) 'rollback: the port still listens -> unknown'
Check ((Get-RollbackVerdict 0 'installed_same' (Raw 'installed_other_or_partial' -port 'listeners=0')).Exit -eq 6) 'rollback: something is left -> unknown'
Check ((Get-RollbackVerdict 13 'installed_same' (Raw 'installed_same')).Kind -eq 'REFUSED') 'rollback: 13 and nothing changed -> refused'
Check ((Get-RollbackVerdict 17 'installed_same' (Raw 'installed_same')).Kind -eq 'REFUSED') 'rollback: 17 and nothing changed -> refused'
Check ((Get-RollbackVerdict 13 'installed_same' (Raw 'installed_other_or_partial')).Exit -eq 6) 'rollback: refused but the state changed -> unknown'
Check ((Get-RollbackVerdict 13 'installed_same' (Raw 'installed_same') 255).Exit -eq 6) 'rollback: the check after did not run -> unknown'
Check ((Get-RollbackVerdict 255 'installed_same' (Raw 'installed_same')).Exit -eq 6) 'rollback: ssh broke -> unknown'

# --- the approval ---
$S = ('c' * 64)
$good = @('ШАГ=61', 'ДАТА=23.11.2026 12:00', 'ДРОН=bumblebee-e6b1', "MANIFEST_SHA256=$W", "ПАКЕТ_SHA256SUMS=$S", 'СЛОВА_ВЛАДЕЛЬЦА=да', 'НЕЗАВИСИМАЯ_ПРОВЕРКА=review\REVIEW.md', 'СОЗДАЛ=чат 1')
function Gate([string[]]$lines) { return (BBM-GateProblems $lines 'bumblebee-e6b1' $W $S) }
Check ((Gate $good).Count -eq 0) 'approval: a complete one is accepted'
foreach ($c in @(
        @{ n = 'another step'; from = 'ШАГ=61'; to = 'ШАГ=62' },
        @{ n = 'the first drone'; from = 'ДРОН=bumblebee-e6b1'; to = 'ДРОН=bumblebee-20ec' },
        @{ n = 'the second drone'; from = 'ДРОН=bumblebee-e6b1'; to = 'ДРОН=bumblebee-2503' },
        @{ n = 'another MANIFEST'; from = "MANIFEST_SHA256=$W"; to = ('MANIFEST_SHA256=' + ('d' * 64)) },
        @{ n = 'another package (launchers or Pi scripts changed)'; from = "ПАКЕТ_SHA256SUMS=$S"; to = ('ПАКЕТ_SHA256SUMS=' + ('d' * 64)) },
        @{ n = 'no words of the owner'; from = 'СЛОВА_ВЛАДЕЛЬЦА=да'; to = 'СЛОВА_ВЛАДЕЛЬЦА=' },
        @{ n = 'no review'; from = 'НЕЗАВИСИМАЯ_ПРОВЕРКА=review\REVIEW.md'; to = '#НЕЗАВИСИМАЯ_ПРОВЕРКА=review\REVIEW.md' },
        @{ n = 'not written by chat 1'; from = 'СОЗДАЛ=чат 1'; to = 'СОЗДАЛ=GCS' })) {
    $lines = @($good | ForEach-Object { if ($_ -eq $c.from) { $c.to } else { $_ } })
    Check ((Gate $lines).Count -eq 1) ('approval: ' + $c.n + ' -> refused')
}
Check ((Gate @()).Count -ge 6) 'approval: an empty file -> refused'

# --- the package sums ---
$tmp = Join-Path $env:TEMP ('bbm_sums_' + [guid]::NewGuid().ToString('N'))
foreach ($d in '', 'payload', 'pi', 'lib') { New-Item -ItemType Directory -Path (Join-Path $tmp $d) -Force | Out-Null }
$enc = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $tmp 'payload\a.py'), "x = 1`n", $enc)
[IO.File]::WriteAllText((Join-Path $tmp 'pi\b.sh'), "true`n", $enc)
[IO.File]::WriteAllText((Join-Path $tmp 'lib\c.ps1'), "1`n", $enc)
[IO.File]::WriteAllText((Join-Path $tmp '60.cmd'), "@echo off`r`n", $enc)
function Sums { $l = Get-ChildItem -LiteralPath $tmp -Recurse -File | Where-Object { $_.Name -ne 'SHA256SUMS.txt' } | Sort-Object FullName | ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower() + '  ' + ($_.FullName.Substring($tmp.Length + 1) -replace '\\', '/') }; [IO.File]::WriteAllText((Join-Path $tmp 'SHA256SUMS.txt'), (($l -join "`n") + "`n"), $enc) }
Check ((BBM-SumsProblems $tmp)[0] -match 'нет файла SHA256SUMS') 'sums: no sums file -> refused'
Sums
Check ((BBM-SumsProblems $tmp).Count -eq 0) 'sums: an untouched package passes'
[IO.File]::WriteAllText((Join-Path $tmp 'pi\b.sh'), "rm -rf /`n", $enc)
Check (((BBM-SumsProblems $tmp) -join ';') -match 'изменён pi/b.sh') 'sums: a changed Pi script is noticed'
Sums
[IO.File]::WriteAllText((Join-Path $tmp 'pi\new.sh'), "true`n", $enc)
Check (((BBM-SumsProblems $tmp) -join ';') -match 'нет в списке: pi/new.sh') 'sums: a Pi script that is not in the list is noticed'
Sums
Move-Item -LiteralPath (Join-Path $tmp 'lib\c.ps1') -Destination (Join-Path $tmp 'c.aside')
Check (((BBM-SumsProblems $tmp) -join ';') -match 'нет файла lib/c.ps1') 'sums: a missing file is noticed'

Sums
[IO.File]::WriteAllText((Join-Path $tmp 'extra.txt'), "x`n", $enc)
Check (((BBM-SumsProblems $tmp) -join ';') -match 'нет в списке: extra.txt') 'sums: any file that is not in the list is noticed (n5)'
New-Item -ItemType Directory -Path (Join-Path $tmp 'work'), (Join-Path $tmp 'out'), (Join-Path $tmp 'gates') -Force | Out-Null
Move-Item -LiteralPath (Join-Path $tmp 'extra.txt') -Destination (Join-Path $tmp 'work\extra.txt')
[IO.File]::WriteAllText((Join-Path $tmp 'gates\BB_MISSION_PACKAGE.txt'), "x`n", $enc)
[IO.File]::WriteAllText((Join-Path $tmp 'out\log.txt'), "x`n", $enc)
Check ((BBM-SumsProblems $tmp).Count -eq 0) 'sums: work\, out\ and the two approval files may be unlisted'

# --- the package pin (needed by 60 and 62 too) ---
$pinGood = @("ПАКЕТ_SHA256SUMS=$S", 'НЕЗАВИСИМАЯ_ПРОВЕРКА=review\REVIEW3.md', 'ДАТА=23.11.2026', 'СОЗДАЛ=чат 1')
Check ((BBM-PinProblems $pinGood $S).Count -eq 0) 'pin: a complete one is accepted'
Check ((BBM-PinProblems $pinGood ('d' * 64)).Count -eq 1) 'pin: the package was re-summed after the pin (an edited script) -> refused'
Check ((BBM-PinProblems @("ПАКЕТ_SHA256SUMS=$S", 'СОЗДАЛ=чат 1') $S).Count -eq 1) 'pin: no review named -> refused'
Check ((BBM-PinProblems @("ПАКЕТ_SHA256SUMS=$S", 'НЕЗАВИСИМАЯ_ПРОВЕРКА=x', 'СОЗДАЛ=GCS') $S).Count -eq 1) 'pin: not written by chat 1 -> refused'
Check ((BBM-PinProblems @() $S).Count -eq 3) 'pin: an empty file -> refused'
$psText = [IO.File]::ReadAllText((Join-Path $root 'run_bb_mission.ps1'))
Check ($psText.IndexOf('BBM-PinProblems') -gt 0 -and $psText.IndexOf('BBM-PinProblems') -lt $psText.IndexOf('BB-FindSsh')) 'the pin is checked before any connection'
Check ($psText.IndexOf("if (`$Mode -eq 'generate')") -lt $psText.IndexOf('BBM-PinProblems')) 'generate (no connection) does not need the pin'

# --- the launcher never names the first drone's address except to avoid it ---
$ps = [IO.File]::ReadAllText((Join-Path $root 'run_bb_mission.ps1'))
$lib = [IO.File]::ReadAllText((Join-Path $root 'lib\bb_common_e6b1.ps1'))
Check (-not $ps.Contains('192.0.2.26')) 'run_bb_mission.ps1 does not contain the address of 20EC'
Check (-not $ps.Contains('192.0.2.72')) 'run_bb_mission.ps1 does not contain the address of 2503'
Check ($lib.Contains("Where-Object { `$_ -ne 26 -and `$_ -ne 72 }")) 'the search by MAC skips .26 and .72'
Check ($lib.Contains("`$script:BB_DroneName = 'bumblebee-e6b1'") -and $lib.Contains("`$script:BB_DroneMac = '2C-CF-67-D7-E6-B1'")) 'the target is bumblebee-e6b1 by name and MAC'
Check ($ps.Contains('BBM-SumsProblems $here') -and $ps.IndexOf('BBM-SumsProblems $here') -lt $ps.IndexOf('BB-FindSsh')) 'the package sums are checked before any connection'

Write-Host ("launcher verdict tests: $($script:n) checks, $($script:bad) failed")
exit $script:bad
