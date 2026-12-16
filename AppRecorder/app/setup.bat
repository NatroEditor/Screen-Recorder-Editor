@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%~dp0"
if errorlevel 1 exit /b 1
title App Recorder - Launcher
set "APPREC_HOME=%LOCALAPPDATA%\AppRecorder"
set "ENV=%APPREC_HOME%\python-env"
set "APPREC_RUNTIME=%APPREC_HOME%\Python312"
if not exist "%APPREC_HOME%" mkdir "%APPREC_HOME%"
if errorlevel 1 goto error

rem Reuse the existing app environment when it works.
if exist "%ENV%\Scripts\python.exe" (
    "%ENV%\Scripts\python.exe" -c "import sys,struct,tkinter,pip; assert sys.version_info[:2] in ((3,11),(3,12)); assert struct.calcsize('P')==8" >nul 2>nul
    if not errorlevel 1 goto deps
)

echo [5%% setup] Checking for a compatible Python installation...
if exist "%APPREC_RUNTIME%\python.exe" (
    call :try_python "%APPREC_RUNTIME%\python.exe"
    if not errorlevel 1 goto deps
)
where py.exe >nul 2>nul
if not errorlevel 1 (
    call :try_python py.exe -3.12
    if not errorlevel 1 goto deps
    call :try_python py.exe -3.11
    if not errorlevel 1 goto deps
)
for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    echo(%%P| findstr /i /l /c:"\WindowsApps\" >nul
    if errorlevel 1 (
        call :try_python "%%P"
        if not errorlevel 1 goto deps
    )
)

echo Python is missing. Downloading and installing Python 3.12 64-bit automatically...
echo First-time setup needs internet access. No administrator access is normally needed.
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0install_python.ps1"
if errorlevel 1 goto error
call :try_python "%APPREC_RUNTIME%\python.exe"
if errorlevel 1 goto error

:deps
echo [65%% setup] Checking recording components...
"%ENV%\Scripts\python.exe" -c "import cv2,numpy,windows_capture,tkinter,imageio_ffmpeg,sounddevice; from importlib.metadata import version; assert version('windows-capture')=='2.0.1'; assert version('opencv-python')=='4.12.0.88'; assert version('imageio-ffmpeg')=='0.6.0'" >nul 2>nul
if errorlevel 1 (
    echo [65%% setup] Installing recording components...
    "%ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: --log "%APPREC_HOME%\dependency-install.log" -r requirements.txt
    if errorlevel 1 goto error
)
"%ENV%\Scripts\python.exe" -c "from proctap import ProcessAudioCapture; from importlib.metadata import version; assert version('proc-tap')=='1.1.1'" >nul 2>nul
if errorlevel 1 (
    echo [85%% setup] Installing isolated application audio capture...
    "%ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: --log "%APPREC_HOME%\dependency-install.log" proc-tap==1.1.1
    if errorlevel 1 echo Audio capture component unavailable. Window video recording still works; see dependency-install.log.
)
echo [95%% setup] Creating desktop shortcut...
call :desktop_shortcut

echo [100%% setup] Setup complete. Opening App Recorder...
"%ENV%\Scripts\python.exe" recorder.py --minimize-launcher
if errorlevel 1 goto error
exit /b 0

:desktop_shortcut
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "$desk=[Environment]::GetFolderPath('Desktop'); $link=Join-Path $desk 'App Recorder.lnk'; $target=Join-Path $env:ROOT 'START.exe'; $icon=$target; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($link); $s.TargetPath=$target; $s.WorkingDirectory=$env:ROOT; $s.IconLocation=$icon+',0'; $s.Description='Open App Recorder'; $s.Save()"
if errorlevel 1 echo Desktop shortcut could not be created. You can still open START.exe.
exit /b 0

:try_python
rem Only accept 64-bit Python 3.11 or 3.12 with Tk and venv support.
%* -c "import sys,struct,tkinter,venv,ensurepip; assert sys.version_info[:2] in ((3,11),(3,12)); assert struct.calcsize('P')==8" >nul 2>nul
if errorlevel 1 exit /b 1
echo [55%% setup] Preparing the App Recorder Python environment...
%* -m venv --clear "%ENV%"
if errorlevel 1 exit /b 1
"%ENV%\Scripts\python.exe" -c "import tkinter,pip" >nul 2>nul
exit /b %errorlevel%

:error
echo.
echo App Recorder could not start. See the error above.
echo Setup logs, when available: "%APPREC_HOME%"
pause
exit /b 1
