@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" dependency_resolver.py
  if errorlevel 1 pause
  exit /b
)
if exist ".venv\bin\python.exe" (
  ".venv\bin\python.exe" dependency_resolver.py
  if errorlevel 1 pause
  exit /b
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 dependency_resolver.py
  if errorlevel 1 pause
  exit /b
)
where python >nul 2>nul
if not errorlevel 1 (
  python dependency_resolver.py
  if errorlevel 1 pause
  exit /b
)
echo Python 3 is required to run the dependency resolver.
pause
exit /b 1
