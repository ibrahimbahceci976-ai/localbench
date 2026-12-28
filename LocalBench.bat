@echo off
rem LocalBench - start the local web application (http://127.0.0.1:8770)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Ilk kurulum: sanal ortam olusturuluyor...
  python -m venv .venv
)
set PYTHONPATH=%~dp0engine
".venv\Scripts\python.exe" applications\web\server.py %*
pause
