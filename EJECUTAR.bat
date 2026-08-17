@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "Traductor.py"
) else (
    echo Primero ejecuta INSTALAR_DEPENDENCIAS.bat
    pause
)
