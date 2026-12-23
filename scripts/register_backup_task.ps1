# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Registers (or replaces) the scheduled task govllm-daily-backup: daily, no window
# (scripts/backup_task.py under pythonw.exe). Run once by the operator (docs/backups.md):
#     powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1 -Pythonw <path to pythonw.exe>
# -WhatIf shows the task without registering it.
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Pythonw,
    [string]$At = '22:00',
    [string]$TaskName = 'govllm-daily-backup'
)
$ErrorActionPreference = 'Stop'
if ((Split-Path $Pythonw -Leaf) -ne 'pythonw.exe' -or -not (Test-Path $Pythonw)) {
    throw "pythonw.exe expected (python.exe would open a window): $Pythonw"
}
$launcher = Join-Path $PSScriptRoot 'backup_task.py'
if (-not (Test-Path $launcher)) { throw "not found: $launcher" }

$action = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"$launcher`"" -WorkingDirectory (Split-Path $PSScriptRoot)
$trigger = New-ScheduledTaskTrigger -Daily -At $At
# Also on battery, and as soon as possible after a missed start (PC off or asleep at 22:00).
# The time limit also closes an unanswered alert box, so it never blocks the next backup.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$task = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description 'Daily backup of the govllm database, without a window (docs/backups.md)'

"$($action.Execute) $($action.Arguments)"
if ($PSCmdlet.ShouldProcess($TaskName, 'Register scheduled task')) {
    Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null
    Get-ScheduledTaskInfo -TaskName $TaskName | Select-Object TaskName, NextRunTime
}
