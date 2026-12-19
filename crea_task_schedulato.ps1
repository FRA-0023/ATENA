# Script PowerShell per creare il Task Schedulato di Windows in modalità invisibile

$TaskName = "ATENA_Vault_Sync"
$VbsPath = Join-Path $PSScriptRoot "run_sync_hidden.vbs"

$Action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$VbsPath`""
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Days 3650)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

# Registra il task
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Sincronizzazione automatica invisibile del Vault Obsidian per ATENA (hash SHA-256 e ChromaDB)" -Force

Write-Host "[OK] Task Schedulato '$TaskName' registrato con successo! Esecuzione ogni 30 minuti in background."
