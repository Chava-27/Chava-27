@echo off
setlocal
rem Enciende o apaga la tarea programada que escanea C:\Proyectos y sube el taller local al perfil.
set "TAREA=Perfil GitHub - taller local"

for /f "usebackq delims=" %%E in (`powershell -NoProfile -Command "$t = Get-ScheduledTask -TaskName '%TAREA%' -ErrorAction SilentlyContinue; if ($t) { $t.State } else { 'NoExiste' }"`) do set "ESTADO=%%E"

if "%ESTADO%"=="NoExiste" (
    echo La tarea "%TAREA%" no existe. Creala con local\instalar_tarea.ps1.
    pause
    exit /b 1
)

if /i "%ESTADO%"=="Disabled" goto apagada

echo La recoleccion automatica esta ENCENDIDA.
choice /c SN /m "Quieres apagarla"
if errorlevel 2 exit /b 0
schtasks /End /TN "%TAREA%" >nul 2>&1
schtasks /Change /TN "%TAREA%" /DISABLE >nul
if errorlevel 1 (echo No se pudo apagar. & pause & exit /b 1)
echo Apagada.
timeout /t 2 >nul
exit /b 0

:apagada
echo La recoleccion automatica esta APAGADA.
choice /c SN /m "Quieres encenderla"
if errorlevel 2 exit /b 0
schtasks /Change /TN "%TAREA%" /ENABLE >nul
if errorlevel 1 (echo No se pudo encender. & pause & exit /b 1)
echo Encendida.
timeout /t 2 >nul
exit /b 0
