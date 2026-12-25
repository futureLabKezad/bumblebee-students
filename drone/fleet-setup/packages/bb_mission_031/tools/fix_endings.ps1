# PC tool: line ends and byte-order marks as each kind of file of this package needs them.
#   payload\**, pi\*.sh, tests\*.sh, tests\*.py, tools\*.py  -> LF, no BOM (they run on Linux / in WSL)
#   *.cmd                                                    -> CRLF, no BOM (cmd.exe; chcp 65001 inside)
#   run_bb_mission.ps1, lib\*.ps1, tests\test_launcher_verdicts.ps1 -> CRLF, UTF-8 WITH BOM (PowerShell 5.1 needs it for Cyrillic)
# Rewrites a file only when its bytes would change. Prints what it changed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object Text.UTF8Encoding($false)
$bom = [byte[]](0xEF, 0xBB, 0xBF)
function Set-Kind([string]$path, [string]$eol, [bool]$withBom) {
    $old = [IO.File]::ReadAllBytes($path)
    $start = 0
    if ($old.Length -ge 3 -and $old[0] -eq 0xEF -and $old[1] -eq 0xBB -and $old[2] -eq 0xBF) { $start = 3 }
    $text = $utf8.GetString($old, $start, $old.Length - $start) -replace "`r`n", "`n"
    if ($eol -eq 'CRLF') { $text = $text -replace "`n", "`r`n" }
    $body = $utf8.GetBytes($text)
    if ($withBom) { $new = $bom + $body } else { $new = $body }
    if ([Convert]::ToBase64String($new) -ne [Convert]::ToBase64String($old)) { [IO.File]::WriteAllBytes($path, $new); Write-Host ('fixed ' + $path.Substring($root.Length + 1)) }
}
Get-ChildItem -LiteralPath (Join-Path $root 'payload') -Recurse -File |
    Where-Object { $_.FullName -notlike '*\__pycache__\*' -and ($_.Extension -in '.py', '.sh', '.service', '.socket' -or $_.Name -eq 'MANIFEST') } |
    ForEach-Object { Set-Kind $_.FullName 'LF' $false }
foreach ($pat in 'pi\*.sh', 'tests\*.sh', 'tests\*.py', 'tools\*.py') { Get-ChildItem -Path (Join-Path $root $pat) -File | ForEach-Object { Set-Kind $_.FullName 'LF' $false } }
Get-ChildItem -LiteralPath $root -Filter *.cmd -File | ForEach-Object { Set-Kind $_.FullName 'CRLF' $false }
foreach ($f in 'run_bb_mission.ps1', 'lib\bb_common_e6b1.ps1', 'lib\bb_mission_verdicts.ps1', 'tests\test_launcher_verdicts.ps1') { Set-Kind (Join-Path $root $f) 'CRLF' $true }
Write-Host 'line ends checked'
