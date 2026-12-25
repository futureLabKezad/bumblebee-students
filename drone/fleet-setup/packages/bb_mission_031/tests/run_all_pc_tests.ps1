# PC only: every test of this package, one after another. Nothing goes to any drone.
#   1. the launcher writes the Pi scripts twice (-Mode generate, no connection) into work\gen_pi_<time>
#   2. Python tests in WSL: the server, the sandbox relay, the journals, the Pi scripts in a fake root
#   3. the sandbox under a real systemd (transient user units in WSL)
#   4. payload\MANIFEST and SHA256SUMS.txt equal the files; the launcher's decisions on made-up outputs
#   5. the ROS side of the server with real ROS 2 messages, in a ROS domain of its own (no simulator)
# Logs: work\*.log. Exit 0 only if everything passed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:BB_NO_PAUSE = '1'
$bad = 0
python -B tools\make_manifest.py --check
if ($LASTEXITCODE -ne 0) { $bad++ }
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'tools\make_sums.ps1') -Check
if ($LASTEXITCODE -ne 0) { $bad++ }
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'tests\test_launcher_verdicts.ps1') > (Join-Path $root 'work\launcher_verdicts.log')
if ($LASTEXITCODE -ne 0) { $bad++ }
Get-Content (Join-Path $root 'work\launcher_verdicts.log') -Encoding utf8 | Where-Object { $_ -match '^(FAIL|launcher verdict tests)' }
$gen = Join-Path $root ('work\gen_pi_' + (Get-Date).ToString('yyyyMMdd_HHmmss'))
$env:BB_KIT_OUT = $gen
foreach ($i in 1, 2) {
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'run_bb_mission.ps1') -Mode generate | Select-Object -Last 1
    if ($LASTEXITCODE -ne 0) { $bad++ }
    Start-Sleep -Seconds 1
}
Remove-Item Env:\BB_KIT_OUT
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'tools\wsl_run.ps1') -Script tests/run_tests.sh -TimeoutSec 600
if ($LASTEXITCODE -ne 0) { $bad++ }
Get-Content (Join-Path $root 'work\run_tests.log.err') -Encoding utf8 | Where-Object { $_ -match '^(Ran |OK|FAILED|FAIL:|ERROR:)' }
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'tools\wsl_run.ps1') -Script tests/systemd_user_test.sh -TimeoutSec 300
if ($LASTEXITCODE -ne 0) { $bad++ }
Get-Content (Join-Path $root 'work\systemd_user_test.log') -Encoding utf8 | Where-Object { $_ -match '^(PASS|FAIL|ALL PASS|SOME FAILED)' }
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'tools\wsl_run.ps1') -Script tests/ros_isolated_test.sh -TimeoutSec 180
if ($LASTEXITCODE -ne 0) { $bad++ }
Get-Content (Join-Path $root 'work\ros_isolated_test.log') -Encoding utf8 | Where-Object { $_ -match '^(PASS|FAIL|SKIP|ALL PASS|SOME FAILED)' }
if ($bad -eq 0) { Write-Host 'ALL PC TESTS PASSED' } else { Write-Host ("PC TESTS: $bad part(s) FAILED") }
exit $bad
