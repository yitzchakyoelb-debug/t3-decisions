# Starts the tool, now and at every Windows sign-in. Safe to run again. Undo: .\install.ps1 -Remove
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$server = Join-Path $PSScriptRoot 'server.py'
$url = 'http://127.0.0.1:47391/'
$links = 'Startup', 'Desktop' | ForEach-Object { Join-Path ([Environment]::GetFolderPath($_)) 'T3 Decisions.lnk' }

Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine.Contains($server) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
if ($Remove) {
    $links | Where-Object { Test-Path $_ } | Remove-Item
    'Removed. Also delete the button from your T3 projects. The list itself is in state.json.'
    return
}

if (-not (Test-Path "$HOME\.t3\userdata\statev2.sqlite")) { throw 'T3 Code data was not found. Open T3 Code once, then run this again.' }
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { Write-Warning 'claude was not found. The list works, but the AI checks will not.' }
$base = & python -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11 or newer is needed'; print(sys.base_prefix)"
if ($LASTEXITCODE) { throw 'Python 3.11 or newer is needed.' }
$pythonw = Join-Path $base 'pythonw.exe'

$shell = New-Object -ComObject WScript.Shell
$t3 = Get-ChildItem "$env:LOCALAPPDATA\Programs\t3code\T3 Code*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
foreach ($path in $links) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $pythonw
    $s.Arguments = "`"$server`"" + $(if ($path -eq $links[1]) { ' --window' })
    $s.WorkingDirectory = $PSScriptRoot
    if ($t3) { $s.IconLocation = "$($t3.FullName),0" }
    $s.Save()
}

# Not Start-Process: a child of a T3 terminal or an agent closes together with it.
$null = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = "`"$pythonw`" `"$server`""; CurrentDirectory = $PSScriptRoot }
foreach ($i in 1..20) {
    Start-Sleep -Milliseconds 500
    try { $up = (Invoke-RestMethod "${url}ping").app -eq 't3-decisions' } catch { $up = $false }
    if ($up) { break }
}
if (-not $up) { throw "The tool did not start. Run it in a terminal to see why: python `"$server`"" }
"Running at $url"
''
'Command for the button in T3 (see README):'
"$pythonw $server; exit"
