"""Run on 64-bit Windows with Python 3.12 and build dependencies installed."""
from pathlib import Path
import subprocess
import sys
import shutil

root = Path(__file__).resolve().parent.parent
if sys.platform != "win32":
    raise SystemExit("Build this Windows executable on Windows, or use the GitHub Actions workflow.")
args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--noupx", "--name", "START", "--icon", str(root / "app" / "START.ico"), "--add-data", str(root / "app" / "START.ico") + ";.", "--contents-directory", "_internal", "--distpath", str(root / "dist"), "--workpath", str(root / "build"), "--specpath", str(root / "build"), "--paths", str(root / "app"), "--hidden-import", "recorder", "--collect-all", "windows_capture", "--collect-all", "proctap", "--collect-all", "imageio_ffmpeg", "--collect-all", "sounddevice", "--collect-all", "_sounddevice_data", "--copy-metadata", "proc-tap", "--copy-metadata", "windows-capture", "--copy-metadata", "imageio-ffmpeg", str(root / "app" / "packaged_entry.py")]
subprocess.run(args, check=True, cwd=root)
output = root / "dist" / "START"
report = root / "build" / "smoke-test.txt"
report.unlink(missing_ok=True)
subprocess.run([str(output / "START.exe"), "--self-test", str(report)], check=True, timeout=90)
if not report.is_file():
    raise RuntimeError("Bundled dependency smoke test did not complete")
print(report.read_text(encoding="utf-8"))
shutil.copy2(root / "app" / "Open_Audio_Diagnostic.bat", output / "_internal" / "Open_Audio_Diagnostic.bat")
shutil.copy2(root / "app" / "README.txt", output / "_internal" / "README.txt")
release = root / "dist" / "AppRecorder"
if release.exists():
    shutil.rmtree(release)
output.rename(release)
shutil.make_archive(str(root / "dist" / "AppRecorder_Windows_x64"), "zip", root_dir=release.parent, base_dir=release.name)
