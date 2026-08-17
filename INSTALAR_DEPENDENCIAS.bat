@echo off
title Instalacion - Tu asistente Sayira de confianza
echo Instalando el motor de transcripcion y el soporte de microfono...
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Instalacion terminada. Ya puedes abrir EJECUTAR.bat.
pause
