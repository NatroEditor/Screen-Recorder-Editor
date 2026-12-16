APP RECORDER - Windows 10 (updated, 1903+; newer builds recommended) / Windows 11, 64-bit

1. Extract the entire ZIP to a normal folder.
2. Double-click START.exe. On first run, it installs the Python
   dependencies into a private virtual environment under LocalAppData.
   If Python is missing, install 64-bit Python 3.11 or 3.12 from python.org,
   then run the BAT again. An internet connection is needed for first setup.
3. On the main menu, click New Save, enter a name, then click the named
   save button. Open the application you want to record and select its window.
   The list refreshes automatically.
4. Ctrl+F9 starts/stops recording. Ctrl+F10 stops and saves. The app shows
   which shortcuts are successfully registered. To change them, click a hotkey box and press the desired key or
   combination (e.g. F8, Ctrl+Shift+R). It saves automatically. Right-click
   a box to clear and disable that shortcut immediately. At least one must
   remain assigned. Windows may reserve some keys or reject conflicts. You can also use the onscreen buttons.
5. Videos default to your user Videos\AppRecorder folder. Open folder takes
   you to the chosen output folder. The filename includes date/time and title.

MP4 with application-only audio where supported (see V29 below). The selected window is captured by
its Windows handle; it never falls back to a screen/monitor capture. Separate
windows, protected content, some exclusive-fullscreen games and minimized
windows may not capture correctly. Try windowed or borderless mode. Windows
may show its normal capture border. Keep the recorder open; shortcuts work
when other applications are focused. Closing the recorder saves any recording.
Only explicitly selected local windows are recorded; no video is uploaded.
Source is included. Windows runtime behavior has not been tested in the
Linux build environment. Start with a short Notepad or browser test recording.

VERSION 8: Named save buttons
New Save creates a named configuration. Click its button to enter the recording
submenu. There is no generic Recording settings link. Up to five saves can be
created, and each button displays its saved start/stop and stop-only hotkeys.
Existing extra profiles, if any, remain available in Edit Saves.
Returning to Main menu or closing the recorder saves applied settings to the
open profile. Hotkey changes are saved immediately. New Save starts with the last used
configuration. Edit Saves manages named settings (not MP4 files), including
loading, updating, renaming and deleting. The preview toggle and thumbnails
are only in the recording submenu. Back and main-menu hotkeys are supported in V18 (see below). The saved keys shown on its button are not a guarantee of availability:
Windows may reject a shortcut; if so, choose a new one in the submenu.
Load restores hotkeys, FPS, output folder, preview preference and the selected
window if its exact title/executable is uniquely available. Otherwise select
it manually. Profiles are stored in %LOCALAPPDATA%\AppRecorder\profiles.json.
Existing settings and videos are not deleted. Close older versions first.

VERSION 9: Shared hotkeys
Assign the same shortcut to both hotkey fields; changes save automatically.
Press once to start recording; press again to stop and save. No double-click
is needed. Holding a key does not repeat the registered shortcut. Both fields
remain saved, and the named save button explains the shared shortcut.
Different shortcuts and single assigned shortcuts still work as before.

VERSION 10: Automatic hotkey saving
Click a shortcut box and press the key combination. The app registers it
and immediately saves the active named profile on success. No Apply button.
Unavailable shortcuts are rejected; previous working bindings are restored
where possible. Right-click to clear a shortcut; at least one must remain.

VERSION 11: Launcher and automatic window list refresh
The command prompt minimizes to the taskbar after the app opens. Initial
dependency installation still shows its progress. The window list updates
when opened and every five seconds in the recording submenu when the list
is closed and no recording is active. Existing selections are preserved
by window handle and process ID; closed windows are removed.

VERSION 12: In-app playback and per-recording edits
Application list refreshes every five seconds (and on opening the dropdown).
The manual Refresh button is removed. Left-click a recording thumbnail to
watch in an App Recorder player window (Play/Pause, Restart, seek slider).
Right-click the specific thumbnail, filename or metadata to open its editing
menu. Right-clicking empty space does not open an editing menu. Trim uses
start/end in seconds or the player's current position; Merge appends the clips
in the order added, starting with the right-clicked recording; Change Speed
accepts 0.25x to 4x. All edits export separate MP4s in the same folder without
changing source videos. Delete permanently removes the clicked video only,
after confirmation. Editing is disabled while recording or exporting. Playback
and exports preserve audio in V29. Mixed-size merges are
scaled and letterboxed to the first clip's size and frame rate. The launcher
installs the additional FFmpeg dependency automatically on first V12 launch.

VERSION 13: Delete is red and appears last in the recording context menu,
separated from the non-destructive editing commands.

VERSION 14: Copy a recording
Right-click a video and select Copy to duplicate only that recording in the
same folder, without re-encoding or overwriting the original. Repeated copies
receive unique filenames. The gallery refreshes after copying. Delete remains
red and at the bottom.

VERSION 15: Merge selection and preview
Right-click a recording and choose Merge. The clicked video is selected
first. Select other recordings directly from the thumbnail list; their
number indicates their playback order. Click Preview to review the ordered
clips and move any clip up or down. Back returns to selection. Save Merge
exports a new MP4 in the reviewed order, leaving all source files unchanged.
The preview shows the clip sequence, not a rendered combined playback.

VERSION 16: The initially selected merge clip can be unselected and
reselected like any other clip. Preview still requires two selected clips.

VERSION 17: Hotkey conflict handling
Existing Windows hotkey registrations are kept when opening saves or changing
other shortcuts. Shared keys are registered only once, and failed changes
keep previous working shortcuts. Real conflicts are shown inline, not as
repeating modal dialogs. Close any older App Recorder instances before
launching this version; another process can still own a global shortcut.

VERSION 18: Enable multiple named recording profiles
Every named save has a green On / red Off button on the main menu. Existing
profiles without an enable preference and newly created saves start Off.
Select the application in each save, return to the main menu, and turn it On.
The enable preference is saved across launches. On means global recording
hotkeys are registered; Off disables those hotkeys (manual Start still works
inside a save). Turning a profile Off stops and saves its active recording.
The same physical hotkey can be shared across multiple enabled profiles.
Each profile starts/stops its own window capture independently, including
while the main menu or a different profile is open. Windows receives only
one registration per physical key. An identical start/stop key triggers one
toggle per profile, not two actions. Separate stop-only keys still work.
The main menu shows each recording's status. Close the app to stop and save
all active recordings. Edit Saves is unavailable while recordings are active.
Window identity is saved when selected, with a unique exact title/executable
fallback when the window reopens. If no unique target is found, no recording
starts for that profile; select its window again. Other profiles are unaffected.
Multiple captures increase CPU/GPU and disk usage; use lower FPS if necessary.
Tested on a Tk interface with simulated Windows hotkey and capture services;
actual concurrent Windows window capture has not been verified.

VERSION 19: Windows error 1409
If an assigned shortcut is already registered elsewhere, the app uses
nonexclusive shared-key mode for that specific shortcut instead of refusing
to enable the profile. It responds once per press, and only checks assigned
keys and their modifiers. The other application can still respond too.
Close older App Recorder versions to avoid duplicate recordings. A named
Windows mutex prevents two copies of V19 or later running together. Shared
mode may miss extremely brief taps or be unavailable on secure desktops.
Settings and videos are unchanged. Tested with simulated Windows APIs;
actual Windows hotkey delivery has not been verified.

VERSION 20: Overlay and crop
Right-click a specific recording and choose Overlay or Crop. Overlay uses
that video as the initial foreground. Choose a background video or still
picture and optionally a different foreground video. Adjust size and both
positions using sliders; the still-frame preview reflects the layout.
A video background defines output duration and resolution, and the top
video disappears when it ends. A picture uses the top video's duration.
Crop lets you drag a rectangle around the part to keep, reset it, and save
that fixed rectangle for the entire video. Dimensions are rounded to even
pixels for MP4 compatibility. Both tools create new MP4 copies
beside the clicked recording and preserve all originals. Existing settings,
hotkeys, and video menu actions are unchanged.
Tested with synthetic MP4 exports, pixel checks, and Tk dialog callbacks on
Linux; actual Windows capture and interface appearance were not retested.

VERSION 21: Adjustable crop rectangle
Draw a selection, then drag inside it to move or drag any edge/corner to
resize. Click inside the selection to use arrow keys for moving. Click an
edge or corner handle to use arrow keys for resizing that handle instead.
No Shift or other modifier is required. Each arrow step is two source pixels
for MP4 compatibility. Drag outside the selection to draw a new crop.
Reset crop restores the full frame. Tested using a real Tk dialog on Linux
with a synthetic MP4 and bounds checks; Windows UI not retested.

VERSION 22: In-app overlay media selection
Both Choose buttons in Overlay open a scrollable thumbnail list of files
in the clicked recording's save folder. Background lists videos and pictures;
Video on top lists videos only. Select a row and click Use selected, or
double-click the row. Browse is optional for files outside the save folder.
Temporary export files are excluded. Tested with a real Tk dialog on Linux,
including thumbnail loading, media filtering, selection and save callback.
Windows UI has not been retested. No other app code was changed.

VERSION 23: Direct overlay positioning and corner presets
Click the top video to select it. Drag inside to move; drag any edge or
corner to resize. Click inside or on a handle, then use the arrow keys
for fine movement or resizing without Shift. The old sliders are removed.
Four corner buttons fill one quarter of the background (even-pixel rounded).
The video is stretched to fill the chosen rectangle, including presets;
preview and export use the same rectangle. Reset restores default placement.

VERSION 24: Overlay start time
Below the corner presets, enter Start overlay at in seconds (decimals
allowed). Zero starts immediately. The foreground begins from its first
frame at that time and plays at its existing speed and duration. There is
no separate duration control; use Trim or Change Speed beforehand. The
background video determines output length, so any excess overlay is cut
off at its end. For a still picture, the output lasts for the delay plus
the overlay video duration. The preview remains a still placement preview.

VERSION 25: Visual overlay timelines and edit history
The overlay editor has a softer dark panel with 2x2 corner presets on the
right. The two aligned thumbnail tracks replace the start-time text field.
Hover over either clip to see its video frame and timestamp. Drag the
lower (Overlay) clip to move its start along the background timeline, or
click empty space on the lower track to set a start. Left/right arrows
move the start by a frame when the timeline has focus. The clip's duration
is not editable here. For a picture background, the timeline provides
extra space for a delayed start. Undo Change / Redo Change replace Reset
placement; they cover placement, resizing, corner presets, source changes
and timing. A new edit clears redo history. Original files stay untouched.
Tested with a real Tk dialog on Linux, synthetic MP4s, frame thumbnails,
hover previews, dragging, undo/redo and a delayed overlay export with pixel
checks. Windows capture and the Windows interface have not been retested.

V26: Overlay editor fits the monitor work area and keeps Cancel, Undo Change, Redo Change and Save overlay copy in a fixed footer. The preview flexes with the window; smaller displays can scroll the editor above the footer.

V27 — Overlay Preview Change
The Preview Change button sits to the right of the placement instructions.
Choose a background and foreground, set placement and timing, then click it to
play the composite in the existing preview area. The timeline shows playback
position. Click Stop Preview to return to placement editing; playback also
returns automatically at the end or when you make an edit. No file is saved
until you click Save overlay copy. V29 adds audio to this preview.

V28 — Automatic overlay role selection
Right-click a normal recording and choose Overlay: it fills Background.
Right-click an App Recorder crop export (filename contains _cropped): it
fills Video on top instead. Further trimmed, speed-adjusted or copied crop
exports retain this filename-based hint. Overlay exports are treated as
normal clips. The other track remains empty until you choose a file.
Background picker prioritizes normal videos and pictures; foreground picker
prioritizes cropped videos. Both still allow manual selection of any supported
file. A renamed crop without its crop marker is treated as a normal clip.
Tested both entry paths, picker ordering, missing-track controls, undo/redo,
preview and real MP4 export using Tk on Linux. Windows not retested.

V29 — Application-only audio
On supported Windows builds, the recorder uses capturekit WASAPI process
loopback for the selected window owner PID and its child processes. No
microphone or whole-system audio is requested. Audio for separate processes
that are not descendants cannot be included by this capture mode. Multiple
windows in a single process may share the same audio. Microsoft's documented
minimum build for process loopback is 20348. On older or unsupported systems,
or when audio recording cannot start, the original window-only recorder is
used with an explicit warning. New audio recording uses capturekit's
synchronized video/audio MP4 recorder; Windows capture remains untested here.
Existing silent videos cannot gain their original sound retroactively.
Overlay Audio: Background (default), Overlay, or Both. The overlay audio
is delayed with the overlay timeline and ends with the visible clip. Both
uses a limiter to prevent clipping. Trim, Crop, Speed and Merge preserve audio
where present; silent parts of mixed merges are filled with silence.
Local preview audio is played using sounddevice and FFmpeg.


V30 — Audio capture repair and file clipboard
Copy now uses the Windows file clipboard (CF_HDROP), not a duplicate MP4.
Paste with Ctrl+V in Explorer or applications that accept clipboard files.
The new independent proc-tap capture path records the selected PID and its
process tree only; no microphone or desktop mix fallback. The app reports
missing or silent audio and writes diagnostic details to:
%LOCALAPPDATA%\AppRecorder\audio-diagnostic.log
The player reports whether an MP4 has an audio stream. Already silent clips
cannot have their missing audio recovered. New recordings must be made.
Windows capture and playback require a real Windows test.

V31 — Correct ProcTap 1.1.1 API and callback frame counts
The installed package exposes ProcessAudioCapture, not the obsolete ProcTap / StreamConfig names. Its callback uses -1 for the frame count; derive the count from stereo float32 bytes. The recorder reports when nonzero samples arrive, shows the final audio status on the main menu, and logs the Windows build and first packet. Run Open_Audio_Diagnostic.bat after a test recording to see the log if capture still fails. No desktop or microphone fallback is used. Windows capture is not verified here.

V32 — Final audio and preview playback
Natural playback EOF waits for queued audio to drain instead of aborting it. Manual pause, seek and close still cancel playback. Both Watch/Trim and Overlay Preview Change wait at the end, with a five-second safety limit. Recording shutdown allows up to 1.5 seconds for delayed process-specific audio packets before closing the capture, and trims audio to the video duration. If the captured audio coverage is still more than 150ms short, the app reports the missing tail and logs actual sample coverage. No system-wide audio fallback. Existing missing audio cannot be restored.

V33 — Click-to-jump scroll controls
Click anywhere on the Watch or Trim seek bar to jump to that time. Dragging
also previews the selected frame; if playing, audio resumes at the new
position when the mouse is released. Clicking the end does not automatically
restart the clip. All themed scrollbar tracks (gallery, merge list, overlay
media list, overlay viewport and application dropdown) now jump to the clicked
position rather than moving one page. Dragging, arrows and wheel scrolling
remain supported. Existing overlay timing track behavior is unchanged.

V34 — Custom frame rate
Choose Custom… in the frame-rate dropdown and enter a whole number from
1 to 240 FPS. The selected value is stored automatically in the current
profile and appears in the dropdown. Cancel leaves the previous value.
The requested FPS is the output rate, not a guarantee of new captured frames;
actual capture depends on the application, display and system performance.

V35 — Simplified Edit Saves
Only three bottom buttons: Save (create a named save from current settings),
Rename, Delete and Back. Open saves from their main-menu buttons; changes save
automatically. The five-save limit and deletion confirmation still apply.

V36 — Change Speed submenu
Right-click a recording and choose Change Speed. Edit New duration (seconds)
or Speed multiplier; the other field updates automatically. Presets 2x, 4x
and 8x are available. Supported custom speeds are 0.125x–8x, with at least
one output video frame. Save speed copy exports a new MP4 beside the source;
Back closes without saving. Audio is time-stretched using chained atempo
filters and synchronized to the output frame duration. Actual duration is
rounded to the nearest output frame. Tested linked fields, presets and real
MP4 video/audio exports on Linux; live Windows testing remains unverified.

V37 — Reset speed
The Change Speed dialog has a Reset button beside Back. Reset restores 1x
and the original duration, without exporting or changing the source file.

V38 — Audio-clock preview synchronization
Watch and Overlay Preview follow the audio output clock, skipping late video frames when needed. The audio diagnostic now logs raw capture coverage, first/last audio callback and signal, and encoder timing. This release does not guess a fixed recording offset or invent audio absent from the file.

V39 — Speed audio and duration verification
Speed changes default to scaling audio pitch and tempo together. Enable
Preserve audio pitch to use the former time-stretch behavior. Audio samples
are placed on a normalized clock and trimmed to the actual output frame
count. Speed export checks its video frame count and expected audio track.
Estimated output shows frame-rounded duration; gallery lengths show hundredths
of seconds. After export, choose Yes to watch the exact new speed copy.

VERSION 40: Real-time recording duration
The earlier recorder could save fewer frames than the requested frame rate when
encoding was overloaded. Missing frame slots are now tracked against monotonic
time and filled after capture, keeping the recorded duration and audio timeline
aligned. This can increase saving time and repeat frames under heavy load; it
cannot recreate uncaptured pictures. The normal no-drop path is unchanged.
Diagnostic logs include real elapsed duration, target frames, missed slots,
encoder lag and audio callback timing. If timing repair fails, the source video
and raw audio are retained for recovery. The recorder does not change normal
audio speed or pitch. Close older versions before launching.

V41 - Preserve audio pitch by default
Change Speed opens with Preserve audio pitch checked. Uncheck it to change
pitch along with speed. Speed and duration calculations are unchanged.

V42 - Copy first
Copy is now the first video context menu action. Delete remains red and last.

V43 - Merge playback preview
Preview now prepares a temporary merged MP4 in the background and opens the
in-app player automatically. Close playback to review or reorder the clips.
Play Preview regenerates the current order; Save Merge exports the permanent
copy. Temporary previews are not added to the saved recordings folder.

V44 — Merge Preview: first click prepares the temporary video, with a disabled Preview button and large red animated LOADING VIDEO dots. When ready, click Preview again to play. Reopening playback reuses the prepared video until the clip order changes or the merge menu closes.

V45 — Merge preview loading lock
Only Preview starts preview preparation. Until preparation succeeds or fails,
Preview, Save Merge, Back, reorder arrows, scrolling and the window close
command are locked. The main window also cannot close during preparation.
On completion the controls are restored; click Preview to play the prepared
clip or Save Merge for the normal permanent export. No automatic playback.

V46 — Automatic merge preview playback
Preview preparation still locks the entire merge menu and shows red animated
LOADING VIDEO dots. When preparation succeeds, the in-app player opens and
starts playback automatically. Replays reuse the prepared file. Save Merge
remains a separate action. Failed preparation unlocks the menu without playback.

V47 — Merge preview join markers
The merge preview seek bar now shows a red vertical line at every clip join.
Markers follow the selected order and resize with the player. Click or drag
the bar to seek as before. The standard recording and trim players are unchanged.
Join positions are calculated from normalized clip durations; frame-rate
conversion can shift the visible cut slightly relative to the marker.

V48 — 100 ms drag protection
Click a scrollbar or playback slider to jump directly to that position.
Pointer movement is ignored during the first 100 ms of a left mouse press;
continue holding to drag normally. Quick releases do not seek to the release
position. This applies to themed scrollbars (including dropdowns), standard
playback/trim sliders, marked merge playback, and the overlay timeline.
Mouse-wheel, keyboard and scrollbar arrow behavior remains unchanged.

V49 — Delete Audio
Right-click a recording and choose the red Delete Audio entry between the
separators above Delete. Creates a new _no_audio.mp4 without re-encoding
the picture or changing its duration. Original remains intact. Silent inputs
show a message instead of creating a redundant copy.

V50 — Save a Moment
In each named save's recording settings, below Frame rate, turn Save a Moment On (green) or Off (red). Click Max: 30 seconds to change the limit (1–86400 whole seconds). Existing profiles default to Off. The setting saves automatically per profile and is captured when a recording starts, including recordings started from the main menu with shared hotkeys.
Start and stop recording as usual. When enabled, only the most recent N seconds are retained in the final MP4; shorter clips are unchanged. The recording is captured normally to disk and shortened after stopping, not held in a rolling buffer. The duration limit is not a file-size or live disk-space limit. Long recordings may take additional time to finalize. The tail export preserves the audio track if present, and the original full recording is retained with a warning if shortening fails. Off saves the full recording as before. Existing clips are never modified by the setting.

V51 — Save a Moment dropdown
Choose 15 seconds, 30 seconds, 60 seconds or Custom… from the duration dropdown. Custom values remain in the list and are saved automatically per profile. The green/red toggle and recording behavior are unchanged.

V52 — Click empty overlay timeline tracks
Click the empty Background or Overlay track to open its existing media picker.
The pointer changes to a hand over an empty track. Populated tracks retain
the existing hover previews and overlay timing/drag behavior.
