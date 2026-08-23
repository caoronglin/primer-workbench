@echo off
REM Build the Windows portable zip of Primer3 Workbench.
REM Requires: Python 3.10+, Node 20+, npm, Visual Studio Build Tools
REM Run from a "x64 Native Tools Command Prompt for VS"
setlocal
cd /d "%~dp0\.."

echo ==^> [1/5] Building frontend
cd frontend
call npm run build
if errorlevel 1 goto :fail
cd ..
node scripts\sync-web-assets.mjs
if errorlevel 1 goto :fail

echo ==^> [2/5] Ensuring PyInstaller
python -m pip install pyinstaller==6.22.1 --quiet --disable-pip-version-check
if errorlevel 1 goto :fail

echo ==^> [3/5] Building ntthal/oligotm (if C compiler available)
REM If you have make and MinGW or Visual Studio, this can rebuild native binaries.
REM Otherwise skip — the prebuilt binaries in primer3/src/libprimer3/ will be used.
if exist primer3\src\libprimer3\Makefile (
  cd primer3\src\libprimer3
  nmake /F Makefile.windows 2>nul || echo (skipped native build; continuing with existing binaries)
  cd ..\..\..
)

echo ==^> [4/6] Building Cython extensions for this Python
python setup.py build_ext --inplace
if errorlevel 1 goto :fail

echo ==^> [5/6] PyInstaller build
if exist build rmdir /s /q build
if exist dist\primer-backend rmdir /s /q dist\primer-backend
pyinstaller packaging\primer-backend.spec --noconfirm
if errorlevel 1 goto :fail

echo ==^> [6/6] Assembling portable folder
set PORT=dist\portable\primer-workbench
if exist %PORT% rmdir /s /q %PORT%
mkdir %PORT%
xcopy /e /i /q dist\primer-backend %PORT%\primer-backend\
copy packaging\portable\run-portable.bat %PORT%\primer-workbench.bat
copy packaging\portable\run-portable.sh %PORT%\run-portable.sh
copy src-tauri\icons\icon.png %PORT%\icon.png
copy src-tauri\icons\icon.ico %PORT%\icon.ico

echo ==^> Creating zip
cd dist\portable
if exist primer-workbench-windows-x86_64.zip del primer-workbench-windows-x86_64.zip
powershell -Command "Compress-Archive -Path primer-workbench -DestinationPath primer-workbench-windows-x86_64.zip"
cd ..\..
echo.
echo Done. Artifact: dist\portable\primer-workbench-windows-x86_64.zip
echo Extract and double-click primer-workbench.bat to run.
goto :eof

:fail
echo Build failed with error %errorlevel%
exit /b 1
