# Crea (o vuelve a crear) la tarea programada que escanea C:\Proyectos y sube el resumen al perfil.
# Corre al iniciar sesión y cada 2 horas, sin ventana. Para quitarla:
#   Unregister-ScheduledTask -TaskName "Perfil GitHub - taller local" -Confirm:$false

$nombre = "Perfil GitHub - taller local"
$script = Join-Path $PSScriptRoot "escanear_proyectos.py"
# La ruta real de Python (no el alias genérico), con su pythonw.exe para no abrir ventana.
$python = Join-Path (Split-Path (& python -c "import sys; print(sys.executable)")) "pythonw.exe"
$usuario = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$accion = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory (Split-Path $PSScriptRoot)
$cada2h = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(1) -RepetitionInterval (New-TimeSpan -Hours 2)
$alEntrar = New-ScheduledTaskTrigger -AtLogOn -User $usuario
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger $cada2h, $alEntrar -Settings $ajustes `
    -Description "Escanea C:\Proyectos y actualiza el taller local del perfil de GitHub (Chava-27/Chava-27)." -Force | Out-Null
Write-Host "Tarea '$nombre' lista: $python $script"
