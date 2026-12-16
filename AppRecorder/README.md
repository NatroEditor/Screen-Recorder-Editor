# App Recorder V78

Windows 64-bit application-specific video and audio recorder. V52 features are unchanged.

## Run the source version
The included START.exe is a small, unsigned 64-bit Windows launcher with the App Recorder icon. It opens the existing setup console and creates an App Recorder desktop shortcut after setup. Keep the `app/` folder next to it. The Python application sets the same icon on its windows and uses an explicit taskbar identity. The native launcher is not the standalone bundled release; it still needs first-time internet setup. Its source is in `app/launcher.c`.
Extract all files. Double-click `START.exe`. Internet access is needed for first-time setup. The launcher reuses a compatible 64-bit Python 3.11/3.12 if present; otherwise it downloads the official signed Python 3.12.10 Windows installer, verifies its Authenticode signature, installs it per-user into `%LOCALAPPDATA%\AppRecorder\Python312`, and creates an isolated environment. No manual Python installation or PATH change is intended. This compatibility installer is the last full Python 3.12 Windows installer and is not the newest security release. For public distribution, prefer the separately built and tested standalone release. The launcher still minimizes after startup. Supporting scripts and diagnostics are grouped in `app/`.

## Build a release without requiring users to install Python
1. Upload the **contents** of this folder to the root of a GitHub repository, including `.github/workflows/windows-build.yml` (use Git or GitHub Desktop to ensure dotfolders are included).
2. Open **Actions > Build App Recorder for Windows > Run workflow**.
3. After a successful run, download the `AppRecorder-Windows-x64` artifact and extract its inner `AppRecorder_Windows_x64.zip`.
4. Test `START.exe` on Windows with a short recording, audio, playback and export. Then attach the inner ZIP to a GitHub Release. The download includes an `START.exe` and `_internal` folder; extract both together. No separate Python installation should be needed. Do not distribute only the EXE.

The Windows build workflow is supplied but has not been run in this Linux environment. It checks bundled dependencies and FFmpeg, not live capture. Windows-specific audio support still depends on the OS build. The source launcher now bootstraps Python automatically when needed; the Windows installer path has not yet been tested on a clean VM.

To build locally on 64-bit Windows, install Python 3.12 and run `py -3.12 -m pip install --only-binary=:all: -r app/requirements-build.txt`, then `py -3.12 app/build_windows.py`.

User profiles and logs stay in `%LOCALAPPDATA%\AppRecorder`. Videos remain in the existing save folder. See `app/README.txt` for feature history.

Before public distribution, review the licenses for all bundled dependencies (including the FFmpeg build); the supplied workflow is not a licensing audit.

### Custom spatial presets (V68)
Crop and Overlay each have three reusable size-and-position slots. Click an empty slot to save the current rectangle with a name; click an occupied slot to apply it. Right-click to rename, edit coordinates, update from the current rectangle, or delete. Geometry scales proportionally for different frame sizes. The four built-in overlay corner buttons remain available.

### Overlay preview layout (V69)
The editor now reserves an aspect-ratio-aware preview instead of shrinking it to fit the remaining space. Scroll down for timing and presets on small displays; the action buttons remain in the fixed footer.

### Smooth window movement (V71)
Moving the window no longer triggers scaling or size saves. During a resize, the existing layout remains in place until the drag settles; then text, controls and thumbnails scale to the final size. Thumbnail resizing is spread across UI updates. The saved dimensions and safe startup position remain in effect. Native Windows move/resize detection still requires live Windows testing.

### Live resize (V72)
Restores proportional live scaling while resizing. Layout updates are limited to one pending pass at approximately 65 ms intervals. Only changed style settings are applied; decoded thumbnail pixels are reused, with visible cards updated first. Disk writes and new gallery loading wait until movement settles. Windows native drag performance has not been verified.

### Live resize optimization (V73)
Shared named fonts, cached visible-page widget metrics and coalesced gallery scroll-region updates reduce redraw work during resizing. Live scale updates remain enabled; window size is saved after resizing. Actual Windows drag smoothness requires testing.

### Adaptive Trim window (V74)
Trim opens at a fresh size based on the selected video aspect ratio and usable monitor area. The playback and trimming controls are reserved before the preview expands. The window opens centered on the parent monitor rather than restoring old trim coordinates.

### Adaptive video windows (V75)
Watch, Trim, Merge Preview and Crop open with an aspect-aware video area and fixed controls. Overlay chooses its initial window dimensions from the background media and refits when the background changes; on narrower windows, timing and presets stack, with scrollable settings. Preview areas follow the original aspect ratio and unused surrounding space matches the dark interface. Extremely tall clips or small displays may still have unused space because controls must fit. Source footage and export behavior are unchanged. Tested with synthetic media and an existing recording under Linux/Xvfb; native Windows window sizing still needs testing.

### Aspect ratio locks (V76)
Crop and Overlay have an optional Lock aspect ratio checkbox for proportional drawing/resizing with mouse and arrows. Movement does not change the rectangle size. Explicit presets still restore exact saved geometry and establish a new ratio. Watch, Trim, Merge Preview, Crop and Overlay also offer Lock window aspect ratio, which keeps the current dialog shape when resized. Media previews always preserve their source ratio. Locks start off; overlay background changes recalculate the window shape.

### Fixed-control editor layout (V77)
The Overlay editor reserves space for every control before sizing the video preview, with timing and presets alongside the preview on wider screens and below it on narrower screens. The two timeline tracks and action buttons remain visible without a vertical editor scrollbar at tested display sizes. Extremely small usable screen areas may still limit the layout. Window aspect ratio locking was removed from Watch, Trim, Merge Preview, Crop and Overlay; the media rectangle aspect ratio lock remains in Crop and Overlay. Preview scaling continues to preserve the source proportions. Tested on Linux/Xvfb; Windows sizing is not yet verified.

### Prominent aspect ratio toggle (V78)
Crop and Overlay now use a larger, bold Lock Aspect Ratio: On/Off button. Green means enabled; the default is Off. The overlay toggle is disabled until both media sources are selected.
