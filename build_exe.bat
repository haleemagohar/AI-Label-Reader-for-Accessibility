@echo off
REM ===========================================================================
REM  Builds dist\AILabelReader.exe  (run on Windows with Python 3.10 or newer).
REM  Double-click this file, or run  .\build_exe.bat  in PowerShell.
REM  Every step stops the script if it fails, so a broken build is never made.
REM ===========================================================================
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating the virtual environment .venv ...
    py -3 -m venv .venv 2>nul || python -m venv .venv || goto :error
)
set "PY=.venv\Scripts\python.exe"

echo Installing packages ...
"%PY%" -m pip install --upgrade pip || goto :error
"%PY%" -m pip install -r requirements-dev.txt || goto :error

echo Running the tests (a test window opens and closes by itself) ...
"%PY%" -m pytest -q || goto :error

REM PyInstaller work files go to %%TEMP%% so OneDrive cannot lock them during the build.
set "WORK=%TEMP%\AILabelReader_build"
echo Building the .exe ...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name AILabelReader --paths src ^
    --workpath "%WORK%" --specpath "%WORK%" --distpath dist ^
    --hidden-import pyttsx3.drivers --hidden-import pyttsx3.drivers.sapi5 ^
    --collect-submodules comtypes ^
    src\main.py || goto :error

echo.
echo SUCCESS: dist\AILabelReader.exe
pause
exit /b 0

:error
echo.
echo BUILD FAILED at the step shown above. Copy everything in this window and send it.
pause
exit /b 1
