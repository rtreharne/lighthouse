# Puts a "Lighthouse" shortcut on your Desktop and in the Start menu (so Windows search finds it).
#   .\install-shortcuts.ps1                      create or refresh them
#   .\install-shortcuts.ps1 -Remove              take them away again
#   .\install-shortcuts.ps1 -Url https://...     a different Canvas address
# The shortcut starts the normal program (no debug port, no console window).
param(
    [string]$Url = "https://canvas.liverpool.ac.uk",
    [switch]$Remove
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $here ".venv\Scripts\pythonw.exe"
$places = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))   # Programs = your Start menu

if ($Remove) {
    foreach ($dir in $places) {
        $file = Join-Path $dir "Lighthouse.lnk"
        if (Test-Path $file) { Remove-Item $file; "Removed $file" }
    }
    return
}
if (-not (Test-Path $python)) { throw "Cannot find $python. Set up the .venv first (see README)." }

$shell = New-Object -ComObject WScript.Shell
foreach ($dir in $places) {
    $link = $shell.CreateShortcut((Join-Path $dir "Lighthouse.lnk"))
    $link.TargetPath = $python
    $link.Arguments = "`"$(Join-Path $here 'audit.py')`" $Url"
    $link.WorkingDirectory = $here
    $link.IconLocation = (Join-Path $here "assets\lighthouse.ico") + ",0"
    $link.Description = "Lighthouse: your Canvas assignments, submissions and extensions"
    $link.Save()
    "Created $(Join-Path $dir 'Lighthouse.lnk')"
}
