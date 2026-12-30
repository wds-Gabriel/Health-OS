<#
.SYNOPSIS
    Registra a tarefa agendada diária do Personal Health OS no Agendador de Tarefas do Windows 10.
.DESCRIPTION
    Executa `python -m src.reporting.daily_job` diariamente no horário configurado (padrão 07:00),
    usando o Python 3.14.7 do ambiente virtual `.venv`, com StartWhenAvailable ativado caso o PC
    esteja desligado/suspenso no horário.
#>
param(
    [string]$TaskName = "PersonalHealthOS_DailyReport",
    [string]$TriggerTime = "07:00"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    throw "Ambiente virtual não encontrado em '$PythonExe'. Crie a .venv primeiro."
}

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "-m src.reporting.daily_job" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $TriggerTime

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Executa o pipeline diário do Personal Health OS (ingestão Health Sync, Calendar/Tasks, ETL, Gemini e envio por e-mail)." `
    -Force | Out-Null

Write-Host "[OK] Tarefa '$TaskName' registrada diariamente às $TriggerTime." -ForegroundColor Green
Write-Host "     Comando: $PythonExe -m src.reporting.daily_job"
Write-Host "     Diretório: $ProjectRoot"
Write-Host "     Para testar manualmente: Start-ScheduledTask -TaskName '$TaskName'"
