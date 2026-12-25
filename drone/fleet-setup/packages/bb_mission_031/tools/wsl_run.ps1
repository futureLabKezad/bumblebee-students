# PC helper: runs one script of this package in WSL (Ubuntu-24.04) and waits for it, without
# piping (a pipe hangs when the script leaves a process behind). Output goes to work\<name>.log.
#   powershell -File tools\wsl_run.ps1 tests/run_tests.sh [-TimeoutSec 300] [-- args]
param([Parameter(Mandatory = $true)][string]$Script, [int]$TimeoutSec = 300, [string]$Name = '', [string[]]$ScriptArgs = @())
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $root 'work'
if (-not (Test-Path -LiteralPath $work)) { New-Item -ItemType Directory -Path $work | Out-Null }
$full = Join-Path $root ($Script -replace '/', '\')
# shell scripts must have LF line ends: checked, never rewritten here
if ([IO.File]::ReadAllText($full).Contains("`r`n")) { Write-Host "CRLF in $Script - fix the file first"; exit 2 }
if (-not $Name) { $Name = [IO.Path]::GetFileNameWithoutExtension($Script) }
$log = Join-Path $work ($Name + '.log')
$wslPath = '/mnt/' + $root.Substring(0, 1).ToLower() + ($root.Substring(2) -replace '\\', '/') + '/' + $Script
$argList = @('-d', 'Ubuntu-24.04', '--', 'bash', ('"' + $wslPath + '"')) + $ScriptArgs
$p = Start-Process wsl.exe -ArgumentList $argList -PassThru -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError ($log + '.err')
$null = $p.Handle
if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { Stop-Process -Id $p.Id -Force } catch { }; Write-Host "TIMEOUT after $TimeoutSec s: $log"; exit 124 }
$p.WaitForExit()
Write-Host ("exit " + $p.ExitCode + "  log: " + $log)
exit $p.ExitCode
