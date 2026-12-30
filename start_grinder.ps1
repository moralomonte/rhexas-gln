# Mega Rhexas Formal Math Observatory — Continuous 29-Theorem Grinder Launcher
# Safely resumes from any point, deletes temporary multi-GB slices after verification,
# saves signed receipts, commits & pushes to GitHub, and updates https://megarhexas.com/gln live.
param(
    [int]$WaitForPid = 0,
    [switch]$NoPublish,
    [switch]$RetryFailed,
    [string]$Targets = ""
)

Set-Location C:\rhexas-gln
$argsList = @("grind")
if ($WaitForPid -gt 0) { $argsList += @("--wait-for-pid", "$WaitForPid") }
if ($NoPublish) { $argsList += "--no-publish" }
if ($RetryFailed) { $argsList += "--retry-failed" }
if ($Targets) { $argsList += @("--targets", $Targets) }

& C:\rhexas-gln\.venv\Scripts\rhexas-gln.exe @argsList
