@echo off
cd /d "%~dp0"
if not exist "python\python.exe" (
  echo python\python.exe is missing: extract the whole zip first, then run this again.
  pause
  exit /b 1
)
"python\python.exe" install.py %*
echo.
pause
