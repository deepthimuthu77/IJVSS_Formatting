@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" start.py %*
) else (
  py -3.11 -V >nul 2>&1
  if not errorlevel 1 (
    py -3.11 start.py %*
  ) else (
    python -V >nul 2>&1
    if errorlevel 1 (
      echo Install Python 3.11 from https://www.python.org/downloads/windows/ and enable Add Python to PATH.
      pause
      exit /b 1
    )
    python start.py %*
  )
)
if errorlevel 1 pause
