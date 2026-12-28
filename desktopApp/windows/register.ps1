# Use the operator's account, so Ollama sees the same model directory.
param([Parameter(Mandatory)][System.Management.Automation.PSCredential]$Account)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot/../service").Path
$python = (Resolve-Path "$root/.venv/Scripts/python.exe").Path
$ollama = (Get-Command ollama.exe).Source
# Prevent an unattended failure loop until the authenticated entry point is enabled.
Push-Location $root
try {
    & $python -m ripple_service serve --check
    if ($LASTEXITCODE) { throw "Production readiness check failed. No tasks installed." }
} finally { Pop-Location }
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -MultipleInstances IgnoreNew
$trigger = New-ScheduledTaskTrigger -AtStartup
foreach ($task in @(
    @{Name="Ripple Ollama"; File=$ollama; Arguments="serve"},
    @{Name="Ripple AI"; File=$python; Arguments="-m ripple_service serve"}
)) {
    $action = New-ScheduledTaskAction -Execute $task.File -Argument $task.Arguments -WorkingDirectory $root
    Register-ScheduledTask -TaskName $task.Name -Action $action -Trigger $trigger -Settings $settings -User $Account.UserName -Password $Account.GetNetworkCredential().Password
}
