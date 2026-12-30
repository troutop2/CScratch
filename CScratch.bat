@echo off
setlocal
cd /d "%~dp0"
set "CS_PY="
if exist ".venv\Scripts\python.exe" set "CS_PY=.venv\Scripts\python.exe"
if not defined CS_PY if exist ".venv\bin\python.exe" set "CS_PY=.venv\bin\python.exe"
if not defined CS_PY (
  echo Setting up CScratch's Python environment...
  py -3 -m venv .venv
  if errorlevel 1 python -m venv .venv
)
if not defined CS_PY if exist ".venv\Scripts\python.exe" set "CS_PY=.venv\Scripts\python.exe"
if not defined CS_PY if exist ".venv\bin\python.exe" set "CS_PY=.venv\bin\python.exe"
if not defined CS_PY (
  echo Could not create the Python environment. Install Python 3 with Tkinter and try again.
  pause
  exit /b 1
)
"%CS_PY%" -c "from PIL import Image" >nul 2>&1
if errorlevel 1 (
  echo Installing Pillow for CScratch...
  "%CS_PY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Pillow could not be installed. Check your connection and try again.
    pause
    exit /b 1
  )
)
"%CS_PY%" cscratch.py
if errorlevel 1 pause
