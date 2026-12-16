import sys
import runpy
import subprocess
from pathlib import Path
import os

if "--self-test" in sys.argv:
    import tkinter
    import cv2
    import numpy
    import sounddevice
    import imageio_ffmpeg
    from windows_capture import WindowsCapture
    from proctap import ProcessAudioCapture
    import recorder
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-version"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text("Bundled imports and FFmpeg verified. Live capture not tested.", encoding="utf-8")
else:
    try:
        # Give the portable build the same optional desktop entry as the source launcher.
        if getattr(sys, 'frozen', False) and sys.platform == 'win32':
            try:
                env = os.environ.copy()
                env['APPREC_SHORTCUT_TARGET'] = sys.executable
                command = "$ErrorActionPreference='Stop'; $d=[Environment]::GetFolderPath('Desktop'); if ($d -and (Test-Path -LiteralPath $d)) { $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path $d 'App Recorder.lnk')); $s.TargetPath=$env:APPREC_SHORTCUT_TARGET; $s.WorkingDirectory=[IO.Path]::GetDirectoryName($env:APPREC_SHORTCUT_TARGET); $s.IconLocation=$env:APPREC_SHORTCUT_TARGET+',0'; $s.Description='Open App Recorder'; $s.Save() }"
                subprocess.run(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-Command',command], env=env, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0), timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            except (OSError, subprocess.SubprocessError):
                pass
        runpy.run_module("recorder", run_name="__main__")
    except SystemExit:
        raise
    except Exception:
        import traceback
        import ctypes
        log = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "AppRecorder" / "startup-error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(None, f"App Recorder could not start. See {log}", "App Recorder", 0x10)
        raise SystemExit(1)
