@echo off
REM Portable launcher for Primer3 Workbench (Windows, no install required)
REM Just unzip the Windows package and double-click this file, or run from cmd.
setlocal
cd /d "%~dp0"
if not defined PRIMER_DATA_DIR (
  set "PRIMER_DATA_DIR=%LOCALAPPDATA%\primer-workbench"
)
if not defined PRIMER_PORT (
  set "PRIMER_PORT=8787"
)
if not defined PRIMER_HOST (
  set "PRIMER_HOST=127.0.0.1"
)
mkdir "%PRIMER_DATA_DIR%" 2>nul
echo Primer3 Workbench
echo   URL:            http://127.0.0.1:%PRIMER_PORT%/
echo   Data directory: %PRIMER_DATA_DIR%
echo   Close this window to stop the server.
echo.
REM Launch browser
start "" "http://127.0.0.1:%PRIMER_PORT%/"
REM Start server
primer-backend\primer-backend.exe --no-browser --port %PRIMER_PORT% --host 127.0.0.1
endlocal
