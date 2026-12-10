@echo off
setlocal
cd /d "%~dp0"
where npm >nul 2>&1
if errorlevel 1 (
  echo Node.js and npm are required. Install Node.js LTS first.
  exit /b 1
)
set "PY=python"
if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
if defined NOVA_PYTHON set "PY=%NOVA_PYTHON%"
"%PY%" -m pip install "PyQt6-WebEngine>=6.6,<7" || exit /b 1
pushd frontend
call npm install || (popd & exit /b 1)
call npm run build || (popd & exit /b 1)
popd
echo 3D Core ready. Start NOVA and click TRY 3D CORE.
