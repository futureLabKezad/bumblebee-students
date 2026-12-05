# Writes SHA256SUMS.txt: the SHA-256 of every file of this package, in the sha256sum format, sorted, UTF-8, LF.
# Left out: work\ and out\ (scratch and launcher logs), the two files chat 1 writes later and that NAME the sha256
# of this file (gates\BB_MISSION_PACKAGE.txt, gates\BB_MISSION_APPROVED.txt), Python caches, and SHA256SUMS.txt itself.
# The launcher (run_bb_mission.ps1) refuses to run unless the package equals this file, in every mode.
#   powershell -File tools\make_sums.ps1            write the file, print its own sha256
#   powershell -File tools\make_sums.ps1 -Check     only compare; exit 1 if the package differs
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root 'SHA256SUMS.txt'
$skipDirs = @(((Join-Path $root 'work') + '\'), ((Join-Path $root 'out') + '\'))      # each in its own brackets: a comma binds tighter than +
$skipFiles = @($out, (Join-Path $root 'gates\BB_MISSION_APPROVED.txt'), (Join-Path $root 'gates\BB_MISSION_PACKAGE.txt'))
function Test-Listed([string]$f) {
    foreach ($d in $skipDirs) { if ($f.StartsWith($d, [StringComparison]::OrdinalIgnoreCase)) { return $false } }
    foreach ($s in $skipFiles) { if ($f -eq $s) { return $false } }
    return ($f -notlike '*\__pycache__\*')
}
$lines = Get-ChildItem -LiteralPath $root -Recurse -File |
    Where-Object { Test-Listed $_.FullName } |
    Sort-Object FullName |
    ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower() + '  ' + ($_.FullName.Substring($root.Length + 1) -replace '\\', '/') }
$text = ($lines -join "`n") + "`n"
if ($Check) {
    $have = ''
    if (Test-Path -LiteralPath $out) { $have = [IO.File]::ReadAllText($out, [Text.Encoding]::UTF8) }
    if ($have -eq $text) { "SHA256SUMS.txt matches the package: $($lines.Count) files, its sha256 " + (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLower(); exit 0 }
    "SHA256SUMS.txt DIFFERS from the package (run tools\make_sums.ps1 after the last edit)"; exit 1
}
[IO.File]::WriteAllText($out, $text, (New-Object Text.UTF8Encoding($false)))
"SHA256SUMS.txt: $($lines.Count) files, its sha256 " + (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLower()
