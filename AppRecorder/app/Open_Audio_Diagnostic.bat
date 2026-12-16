@echo off
set "LOG=%LOCALAPPDATA%\AppRecorder\audio-diagnostic.log"
if not exist "%LOG%" (
 echo No audio log yet. Run App Recorder and make a new recording first.
 pause
 exit /b 1
)
start "" notepad.exe "%LOG%"
