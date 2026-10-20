@echo off
REM Build the Windows x86_64 portable ZIP for Primer3 Workbench.
REM
REM Prerequisites:
REM   * Windows x64
REM   * Python 3.14+ (from python.org, on PATH)
REM   * Node.js 22+ and pnpm (the only supported package manager; `corepack
REM     enable` provisions the version pinned in frontend/package.json)
REM   * Visual Studio Build Tools with the C++ workload
REM   * GNU make from MSYS2 (CI supplies it with msys2/setup-msys2)
REM
REM Run from an "x64 Native Tools Command Prompt for VS". In GitHub Actions,
REM build the companion .exe files in an MSYS2 shell first, then invoke this
REM script from cmd so setuptools uses the matching MSVC Python toolchain.
REM This script validates those freshly built companions; it never packages
REM stale Linux or macOS binaries.
setlocal EnableExtensions
cd /d "%~dp0\.."

set "PYTHON=python"
set "PORT=dist\portable\primer-workbench"
set "FINAL=primer-workbench-windows-x86_64.zip"

where %PYTHON% >nul 2>nul || (
  echo ERROR: Python was not found on PATH.
  exit /b 1
)
where node >nul 2>nul || (
  echo ERROR: Node.js was not found on PATH.
  exit /b 1
)
where pnpm >nul 2>nul || (
  echo ERROR: pnpm was not found on PATH.
  echo        pnpm is the only supported package manager; run "corepack enable" first.
  exit /b 1
)
REM The CI build deliberately runs MSYS2 make separately: MSVC builds the
REM Python extensions in this cmd invocation, avoiding a mixed MinGW/MSVC ABI.
for %%F in (primer3_core ntthal ntdpal oligotm amplicon3_core long_seq_tm_test) do (
  if not exist "primer3\src\libprimer3\%%F.exe" (
    echo ERROR: Missing primer3\src\libprimer3\%%F.exe.
    echo        Build command binaries first with: make -C primer3/src/libprimer3 clean all TESTOPTS=--windows
    exit /b 1
  )
)

REM ---- 1. Prepare bundled third-party tools ------------------------------
echo ==^> [1/8] Preparing bundled BLAST+ tools
%PYTHON% scripts\prepare_tools.py --platform windows-x86_64
if errorlevel 1 goto :fail

REM ---- 2. Build frontend -------------------------------------------------
echo ==^> [2/8] Building frontend
pushd frontend
call pnpm install --frozen-lockfile
if errorlevel 1 goto :fail
call pnpm run build
if errorlevel 1 goto :fail
popd
node scripts\sync-web-assets.mjs
if errorlevel 1 goto :fail

REM ---- 3. Build native Python extensions ---------------------------------
echo ==> [3/8] Building C extensions with the active MSVC Python toolchain
REM The Primer3 command binaries were built by the prior MSYS2 workflow step.
for %%F in (primer3\*.pyd primer3\*.so) do if exist "%%F" del /q "%%F"
%PYTHON% setup.py build_ext --inplace
if errorlevel 1 goto :fail

REM ---- 4. Install PyInstaller -------------------------------------------
echo ==^> [4/8] Ensuring PyInstaller
if not defined PYINSTALLER_VERSION set "PYINSTALLER_VERSION=6.22.3"
%PYTHON% -m pip install "pyinstaller==%PYINSTALLER_VERSION%" --quiet --disable-pip-version-check
if errorlevel 1 goto :fail

REM ---- 5. Build executable ----------------------------------------------
echo ==^> [5/8] PyInstaller build
if exist build\primer-backend rmdir /s /q build\primer-backend
if exist dist\primer-backend rmdir /s /q dist\primer-backend
%PYTHON% -m PyInstaller packaging\primer-backend.spec --clean --noconfirm
if errorlevel 1 goto :fail
if not exist dist\primer-backend\primer-backend.exe (
  echo ERROR: PyInstaller did not produce primer-backend.exe.
  goto :fail
)

REM ---- 6. Assemble portable folder --------------------------------------
echo ==^> [6/8] Assembling portable folder
if exist "%PORT%" rmdir /s /q "%PORT%"
mkdir "%PORT%" || goto :fail
xcopy /e /i /q /y dist\primer-backend "%PORT%\primer-backend\" >nul
if errorlevel 1 goto :fail
set "BLAST_ARCHIVE="
for /r "%PORT%\primer-backend" %%F in (*win64*.gz) do set "BLAST_ARCHIVE=%%F"
if not defined BLAST_ARCHIVE (
  echo ERROR: portable carrier does not contain the Windows BLAST+ archive.
  goto :fail
)
copy /y packaging\portable\run-portable.bat "%PORT%\primer-workbench.bat" >nul || goto :fail
copy /y packaging\portable\run-portable.sh "%PORT%\run-portable.sh" >nul || goto :fail
copy /y packaging\icons\primer-workbench-1024.png "%PORT%\icon.png" >nul || goto :fail
copy /y packaging\icons\primer-workbench.ico "%PORT%\icon.ico" >nul || goto :fail

> "%PORT%\README.txt" (
  echo Primer3 Workbench — Windows Portable Edition
  echo ===========================================
  echo.
  echo Extract this ZIP anywhere, then double-click primer-workbench.bat.
  echo No Python or Node.js installation is required to run the extracted app.
  echo.
  echo The app opens http://127.0.0.1:8787/ in your default browser.
  echo Close the command window to stop the local server.
  echo.
  echo Data is stored in %%LOCALAPPDATA%%\primer-workbench by default.
  echo Set PRIMER_DATA_DIR, PRIMER_PORT, or PRIMER_HOST before launch to override it.
)

REM ---- 7. Smoke test -----------------------------------------------------
echo ==^> [7/8] Smoke-testing backend
set "PRIMER_DATA_DIR=%TEMP%\primer-workbench-smoke"
rmdir /s /q "%PRIMER_DATA_DIR%" 2>nul
start "Primer3 portable smoke test" /b "%PORT%\primer-backend\primer-backend.exe" --no-browser --host 127.0.0.1 --port 18792
set "SMOKE_OK="
for /l %%I in (1,1,30) do (
  powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 http://127.0.0.1:18792/api/v1/ready; if ($r.StatusCode -eq 200) { exit 0 } } catch { exit 1 }" >nul 2>nul
  if not errorlevel 1 (
    set "SMOKE_OK=1"
    goto :smoke_done
  )
  timeout /t 1 /nobreak >nul
)
:smoke_done
taskkill /f /t /im primer-backend.exe >nul 2>nul
if not defined SMOKE_OK (
  echo ERROR: portable backend failed readiness smoke test.
  goto :fail
)

REM ---- 8. ZIP + checksum -------------------------------------------------
echo ==^> [8/8] Creating ZIP and checksum
pushd dist\portable
if exist "%FINAL%" del /q "%FINAL%"
powershell -NoProfile -Command "Compress-Archive -Path 'primer-workbench' -DestinationPath '%FINAL%' -Force"
if errorlevel 1 goto :fail
powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 '%FINAL%').Hash.ToLower() + '  %FINAL%' | Set-Content -NoNewline '%FINAL%.sha256'"
if errorlevel 1 goto :fail
popd

echo.
echo Done. Artifact: dist\portable\%FINAL%
echo Checksum:       dist\portable\%FINAL%.sha256
echo Extract and double-click primer-workbench.bat to run.
exit /b 0

:fail
set "RC=%ERRORLEVEL%"
popd 2>nul
if "%RC%"=="0" set "RC=1"
echo Build failed with error %RC%.
exit /b %RC%
