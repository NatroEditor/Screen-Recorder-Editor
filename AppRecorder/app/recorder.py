import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import threading, queue, time, os, json, re, traceback, sys, logging
from pathlib import Path
from datetime import datetime
import cv2
from windows_capture import WindowsCapture
from saves import Gallery
from recording_clock import frame_slot, output_count, restore_elapsed_video
from jump_scroll import install_jump_scroll
from window_scale import WindowScale, read_size
from moment import moment_seconds, valid_seconds, limit_recording, MAX_SECONDS
from profiles import ProfileManager, match_window, create_named_save, read_profiles, write_profiles, MAX_SAVES

U = C.WinDLL('user32', use_last_error=True)
K = C.WinDLL('kernel32', use_last_error=True)
U.IsWindow.argtypes = [W.HWND]
U.IsWindowVisible.argtypes = [W.HWND]
U.GetWindowTextLengthW.argtypes = [W.HWND]
U.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
U.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
U.RegisterHotKey.argtypes = [W.HWND, C.c_int, W.UINT, W.UINT]
U.UnregisterHotKey.argtypes = [W.HWND, C.c_int]
U.GetKeyState.argtypes = [C.c_int]
U.GetKeyState.restype = C.c_short
U.GetAsyncKeyState.argtypes = [C.c_int]
U.GetAsyncKeyState.restype = C.c_short
U.PeekMessageW.argtypes = [C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT]
K.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
K.OpenProcess.restype = W.HANDLE
K.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
K.CloseHandle.argtypes = [W.HANDLE]
K.CreateMutexW.argtypes = [C.c_void_p, W.BOOL, W.LPCWSTR]
K.CreateMutexW.restype = W.HANDLE
U.MessageBoxW.argtypes = [W.HWND, W.LPCWSTR, W.LPCWSTR, W.UINT]
U.MessageBoxW.restype = C.c_int
K.GetConsoleWindow.argtypes = []
K.GetConsoleWindow.restype = W.HWND
U.ShowWindowAsync.argtypes = [W.HWND, C.c_int]
U.ShowWindowAsync.restype = W.BOOL

def minimize_launcher():
    hwnd = K.GetConsoleWindow()
    if hwnd:
        U.ShowWindowAsync(hwnd, 7)  # SW_SHOWMINNOACTIVE: minimize without activating console

def restore_launcher():
    hwnd = K.GetConsoleWindow()
    if hwnd:
        U.ShowWindowAsync(hwnd, 9)  # SW_RESTORE on an unexpected startup error

ENUM = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
U.EnumWindows.argtypes = [ENUM, W.LPARAM]
BASE = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'AppRecorder'
CONFIG = BASE / 'settings.json'
PROFILES = BASE / 'profiles.json'
BASE.mkdir(parents=True,exist_ok=True)
logging.basicConfig(filename=str(BASE/'audio-diagnostic.log'),level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',encoding='utf8')
logging.info('App Recorder V78 starting; Windows build %s; Python %s', sys.getwindowsversion().build, sys.version.split()[0])
DEFAULT = {'toggle':'Ctrl+F9', 'stop':'Ctrl+F10', 'fps':'30', 'folder':str(Path.home()/'Videos'/'AppRecorder'), 'show_saves':True, 'moment_enabled':False, 'moment_seconds':30}

FPS_PRESETS = ('15', '30', '60')
FPS_MIN, FPS_MAX = 1, 240
CUSTOM_FPS = 'Custom…'
MOMENT_PRESETS = (15, 30, 60)
CUSTOM_MOMENT = 'Custom…'

def valid_fps(value):
    text = str(value).strip()
    if not re.fullmatch(r'[0-9]{1,3}', text) or not FPS_MIN <= int(text) <= FPS_MAX:
        raise ValueError(f'Choose a whole-number frame rate from {FPS_MIN} to {FPS_MAX} FPS.')
    return int(text)

def load_config():
    try:
        cfg = {**DEFAULT, **json.loads(CONFIG.read_text(encoding='utf8'))}
        try: cfg['fps'] = str(valid_fps(cfg['fps']))
        except ValueError: cfg['fps'] = DEFAULT['fps']
        return cfg
    except Exception: return DEFAULT.copy()

def windows(main_hwnd=None):
    result = []
    @ENUM
    def cb(hwnd, _):
        if not U.IsWindowVisible(hwnd): return True
        n = U.GetWindowTextLengthW(hwnd)
        if not n: return True
        buf = C.create_unicode_buffer(n+1); U.GetWindowTextW(hwnd, buf, n+1)
        pid = W.DWORD(); U.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if not buf.value.strip(): return True
        if pid.value == os.getpid():
            # Include only the recorder's real main window, not its popup
            # selector, video players or editing dialogs.
            if int(hwnd) == main_hwnd:
                icon_path = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'START.ico'
                result.append((int(hwnd), pid.value, 'App Recorder [AppRecorder.exe]', str(icon_path)))
            return True
        exe = 'Application'
        exe_path = ''
        h = K.OpenProcess(0x1000, False, pid.value)
        if h:
            try:
                b = C.create_unicode_buffer(32768); size = W.DWORD(len(b))
                if K.QueryFullProcessImageNameW(h, 0, b, C.byref(size)):
                    exe_path = b.value
                    exe = Path(b.value).name
            finally: K.CloseHandle(h)
        result.append((int(hwnd), pid.value, f'{buf.value}  [{exe}]', exe_path))
        return True
    U.EnumWindows(cb, 0)
    return sorted(result, key=lambda x:x[2].lower())

MODS = {'ALT':1, 'CTRL':2, 'CONTROL':2, 'SHIFT':4, 'WIN':8}
KEYS = {**{chr(i):i for i in range(65,91)}, **{str(i):48+i for i in range(10)}, **{f'F{i}':111+i for i in range(1,25)}, **{f'NUMPAD{i}':96+i for i in range(10)}, 'SPACE':32, 'INSERT':45, 'DELETE':46, 'HOME':36, 'END':35, 'PAGEUP':33, 'PAGEDOWN':34, 'PAUSE':19, 'ESC':27, 'ENTER':13, 'BACKSPACE':8, 'TAB':9, 'LEFT':37, 'UP':38, 'RIGHT':39, 'DOWN':40, 'CAPSLOCK':20, 'NUMLOCK':144, 'SCROLLLOCK':145, 'PRINTSCREEN':44, 'NUMMULTIPLY':106, 'NUMADD':107, 'NUMSUBTRACT':109, 'NUMDECIMAL':110, 'NUMDIVIDE':111, 'SEMICOLON':186, 'EQUALS':187, 'COMMA':188, 'MINUS':189, 'PERIOD':190, 'SLASH':191, 'BACKTICK':192, 'LEFTBRACKET':219, 'BACKSLASH':220, 'RIGHTBRACKET':221, 'QUOTE':222}
VK_NAMES = {v:k for k,v in KEYS.items()}
MODIFIER_VKS = {16,17,18,91,92,160,161,162,163,164,165}
DISPLAY_NAMES = {'PAGEUP':'PageUp','PAGEDOWN':'PageDown','BACKSPACE':'Backspace','CAPSLOCK':'CapsLock','NUMLOCK':'NumLock','SCROLLLOCK':'ScrollLock','PRINTSCREEN':'PrintScreen','LEFTBRACKET':'LeftBracket','RIGHTBRACKET':'RightBracket', **{f'NUMPAD{i}':f'Numpad{i}' for i in range(10)}}
def format_key(mod, name):
    names = [label for bit,label in [(2,'Ctrl'),(1,'Alt'),(4,'Shift'),(8,'Win')] if mod & bit]
    return '+'.join(names+[DISPLAY_NAMES.get(name, name if len(name)==1 or (name.startswith('F') and name[1:].isdigit()) else name.title())])
def parse_key(text):
    parts = [p.strip().upper() for p in text.split('+')]
    if not parts or parts[-1] not in KEYS: raise ValueError('Press a supported keyboard key in the hotkey box.')
    mod = 0
    for p in parts[:-1]:
        if p not in MODS or mod & MODS[p]: raise ValueError('Invalid or repeated modifier: '+p)
        mod |= MODS[p]
    return (mod|0x4000, KEYS[parts[-1]], format_key(mod,parts[-1]))
def pressed_modifiers():
    return sum(bit for bit, vks in [(2,(17,)),(1,(18,)),(4,(16,)),(8,(91,92))] if any(U.GetKeyState(vk) & 0x8000 for vk in vks))

def physical_bindings(mapping):
    """Register a shared start/stop shortcut only once, under the toggle ID."""
    seen=set()
    for i,spec in sorted(mapping.items()):
        if spec[:2] not in seen:
            seen.add(spec[:2]); yield i,spec


def shared_hotkey(mapping):
    return 1 in mapping and 2 in mapping and mapping[1][:2] == mapping[2][:2]


class _ICONINFO(C.Structure):
    _fields_ = [('fIcon', W.BOOL), ('xHotspot', W.DWORD), ('yHotspot', W.DWORD), ('hbmMask', W.HBITMAP), ('hbmColor', W.HBITMAP)]

class _BITMAP(C.Structure):
    _fields_ = [('bmType', C.c_long), ('bmWidth', C.c_long), ('bmHeight', C.c_long), ('bmWidthBytes', C.c_long), ('bmPlanes', C.c_ushort), ('bmBitsPixel', C.c_ushort), ('bmBits', C.c_void_p)]

class _BITMAPINFOHEADER(C.Structure):
    _fields_ = [('biSize', W.DWORD), ('biWidth', C.c_long), ('biHeight', C.c_long), ('biPlanes', W.WORD), ('biBitCount', W.WORD), ('biCompression', W.DWORD), ('biSizeImage', W.DWORD), ('biXPelsPerMeter', C.c_long), ('biYPelsPerMeter', C.c_long), ('biClrUsed', W.DWORD), ('biClrImportant', W.DWORD)]

class _BITMAPINFO(C.Structure):
    _fields_ = [('bmiHeader', _BITMAPINFOHEADER), ('bmiColors', W.DWORD * 3)]

S = C.WinDLL('shell32', use_last_error=True)
G = C.WinDLL('gdi32', use_last_error=True)
S.ExtractIconExW.argtypes = [W.LPCWSTR, C.c_int, C.POINTER(W.HICON), C.POINTER(W.HICON), W.UINT]
U.DestroyIcon.argtypes = [W.HICON]
U.DestroyIcon.restype = W.BOOL
U.GetIconInfo.argtypes = [W.HICON, C.POINTER(_ICONINFO)]
U.GetIconInfo.restype = W.BOOL
G.CreateCompatibleDC.argtypes = [W.HDC]
G.CreateCompatibleDC.restype = W.HDC
G.DeleteDC.argtypes = [W.HDC]
G.DeleteDC.restype = W.BOOL
G.CreateDIBSection.argtypes = [W.HDC, C.POINTER(_BITMAPINFO), W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]
G.CreateDIBSection.restype = W.HBITMAP
G.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
G.SelectObject.restype = W.HGDIOBJ
G.DeleteObject.argtypes = [W.HGDIOBJ]
G.DeleteObject.restype = W.BOOL
U.DrawIconEx.argtypes = [W.HDC, C.c_int, C.c_int, W.HICON, C.c_int, C.c_int, W.UINT, W.HBRUSH, W.UINT]
U.DrawIconEx.restype = W.BOOL
G.GetObjectW.argtypes = [W.HGDIOBJ, C.c_int, C.c_void_p]
G.GetObjectW.restype = C.c_int
DI_NORMAL = 0x0003
DIB_RGB_COLORS = 0


def _fallback_icon(size=16, bg=(17, 24, 39), fg=(229, 231, 235), dot=(239, 68, 68)):
    data = bytearray()
    for y in range(size):
        for x in range(size):
            if 1 <= x < size-1 and 2 <= y < size-2:
                r, g, b = bg
            else:
                r, g, b = (0, 0, 0)
            data.extend((r, g, b))
    cx = size // 2 - 1
    cy = size // 2
    rad = max(2, size // 5)
    for y in range(size):
        for x in range(size):
            if (x-cx)*(x-cx) + (y-cy)*(y-cy) <= rad*rad:
                idx = (y * size + x) * 3
                data[idx:idx+3] = bytes(dot)
    header = f'P6\n{size} {size}\n255\n'.encode('ascii')
    return tk.PhotoImage(data=header + bytes(data), format='PPM')


# Windows can give a window a different icon from its executable, for
# example a Python/Tk application with a custom title-bar icon.
U.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.POINTER(C.c_size_t)]
U.SendMessageTimeoutW.restype = C.c_ssize_t
_get_class_icon = U.GetClassLongPtrW if C.sizeof(C.c_void_p) == 8 else U.GetClassLongW
_get_class_icon.argtypes = [W.HWND, C.c_int]
_get_class_icon.restype = C.c_size_t
S.ExtractIconExW.restype = W.UINT
U.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, C.c_int, C.c_int, W.UINT]
U.LoadImageW.restype = W.HANDLE


def _window_icon(hwnd):
    if not hwnd or not U.IsWindow(hwnd):
        return None
    # Prefer the real small icon; fall back to the large window icon.
    # Bounded waits keep unresponsive external applications from hanging the UI.
    for kind in (0, 1):  # ICON_SMALL, ICON_BIG (explicit icons first)
        result = C.c_size_t()
        ok = U.SendMessageTimeoutW(hwnd, 0x007F, kind, 0, 0x0002, 60, C.byref(result))
        if ok and result.value:
            return result.value
        if not ok:
            break
    for offset in (-34, -14):  # GCLP_HICONSM, GCLP_HICON
        icon = _get_class_icon(hwnd, offset)
        if icon:
            return icon
    return None


def _draw_app_icon(icon, size, bg):
    if not icon:
        return None
    hdc = G.CreateCompatibleDC(None)
    if not hdc:
        return None
    hbmp = old = None
    try:
        bits = C.c_void_p()
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = C.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = size
        bmi.bmiHeader.biHeight = -size
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        hbmp = G.CreateDIBSection(hdc, C.byref(bmi), DIB_RGB_COLORS, C.byref(bits), None, 0)
        if not hbmp or not bits.value:
            return None
        old = G.SelectObject(hdc, hbmp)
        if not old or old == C.c_void_p(-1).value:
            old = None
            return None
        # DrawIconEx handles both modern alpha icons and legacy mask icons.
        # Paint onto the actual row background instead of interpreting every
        # zero alpha value as transparency (legacy icons often have zero alpha).
        r, g, b = bg
        pixels = bytes((b, g, r, 255)) * (size * size)
        C.memmove(bits, pixels, len(pixels))
        if not U.DrawIconEx(hdc, 0, 0, icon, size, size, 0, None, DI_NORMAL):
            return None
        raw = C.string_at(bits, size * size * 4)
        rgb = bytearray(size * size * 3)
        for i in range(size * size):
            rgb[i*3:i*3+3] = raw[i*4:i*4+3][::-1]
        header = f'P6\n{size} {size}\n255\n'.encode('ascii')
        return tk.PhotoImage(data=header + bytes(rgb), format='PPM')
    finally:
        if old:
            G.SelectObject(hdc, old)
        if hbmp:
            G.DeleteObject(hbmp)
        G.DeleteDC(hdc)


def _photo_from_file(path, size, bg):
    if not path or not Path(path).is_file():
        return None
    if Path(path).suffix.casefold() == '.ico':
        icon = U.LoadImageW(None, str(path), 1, size, size, 0x0010)  # IMAGE_ICON, LR_LOADFROMFILE
        if not icon:
            return None
        try:
            return _draw_app_icon(icon, size, bg)
        finally:
            U.DestroyIcon(icon)
    small = W.HICON()
    try:
        if S.ExtractIconExW(str(path), 0, None, C.byref(small), 1) and small:
            return _draw_app_icon(small, size, bg)
    finally:
        if small:
            U.DestroyIcon(small)
    return None


def _legacy_text_input_photo(exe_path, size=16, background='#111827'):
    bg = tuple(int(background[i:i+2], 16) for i in (1, 3, 5)) if isinstance(background, str) and background.startswith('#') and len(background) == 7 else (17, 24, 39)
    if not exe_path or not Path(exe_path).exists():
        return None
    small = W.HICON()
    count = S.ExtractIconExW(str(exe_path), 0, None, C.byref(small), 1)
    if count <= 0 or not small:
        return None
    hdc = G.CreateCompatibleDC(None)
    if not hdc:
        U.DestroyIcon(small)
        return None
    bits = C.c_void_p()
    bmi = _BITMAPINFO()
    bmi.bmiHeader.biSize = C.sizeof(_BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = size
    bmi.bmiHeader.biHeight = -size
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0
    hbmp = G.CreateDIBSection(hdc, C.byref(bmi), DIB_RGB_COLORS, C.byref(bits), None, 0)
    if not hbmp or not bits.value:
        if hbmp: G.DeleteObject(hbmp)
        G.DeleteDC(hdc)
        U.DestroyIcon(small)
        return None
    old = G.SelectObject(hdc, hbmp)
    if not old or old == C.c_void_p(-1).value:
        G.DeleteObject(hbmp)
        G.DeleteDC(hdc)
        U.DestroyIcon(small)
        return None
    try:
        C.memset(bits, 0, size * size * 4)
        if not U.DrawIconEx(hdc, 0, 0, small, size, size, 0, None, DI_NORMAL):
            return None
        raw = C.string_at(bits, size * size * 4)
        rgb = bytearray(size * size * 3)
        br, bgc, bb = bg
        for i in range(size * size):
            b = raw[i * 4 + 0]
            g = raw[i * 4 + 1]
            r = raw[i * 4 + 2]
            a = raw[i * 4 + 3]
            if a and a < 255:
                r = (r * a + br * (255 - a)) // 255
                g = (g * a + bgc * (255 - a)) // 255
                b = (b * a + bb * (255 - a)) // 255
            elif a == 0:
                r, g, b = br, bgc, bb
            off = i * 3
            rgb[off:off+3] = bytes((r, g, b))
        header = f'P6\n{size} {size}\n255\n'.encode('ascii')
        return tk.PhotoImage(data=header + bytes(rgb), format='PPM')
    finally:
        if old:
            G.SelectObject(hdc, old)
        if hbmp:
            G.DeleteObject(hbmp)
        if hdc:
            G.DeleteDC(hdc)
        if small:
            U.DestroyIcon(small)


def _photo_from_window(hwnd, exe_path, size=16, background='#ffffff', own_window=False, title=''):
    bg = tuple(int(background[i:i+2], 16) for i in (1, 3, 5))
    # TextInputHost's window icon is a generic system icon. Its executable
    # icon was displayed correctly before the window-first change in V63.
    is_text_input = Path(exe_path or '').name.casefold() == 'textinputhost.exe' or '[textinputhost.exe]' in title.casefold()
    if is_text_input:
        # Stable visual replica of the previous red Text Input icon.
        # Do not depend on the host executable's changing icon resources.
        photo = tk.PhotoImage(width=size, height=size)
        photo.put('#101010', to=(0, 0, size, size))
        border=max(1, size//8)
        photo.put('#ffffff', to=(border, border, size-border, size-border))
        for y in range(size):
            for x in range(size):
                dx=abs((x+.5)/size-.5); dy=abs((y+.5)/size-.5)
                if (dx<.20 and dy<.20 and dx+dy<.29) or (dx<.08 and dy<.26) or (dy<.08 and dx<.26):
                    photo.put('#ed4048', to=(x,y))
        return photo
    prefer_file = own_window or is_text_input
    if prefer_file:
        photo = _photo_from_file(exe_path, size, bg)
        if photo is not None:
            return photo
    icon = _window_icon(hwnd)
    if icon:
        # Borrowed window/class icon handles must not be destroyed.
        photo = _draw_app_icon(icon, size, bg)
        if photo is not None:
            return photo
    if not prefer_file:
        photo = _photo_from_file(exe_path, size, bg)
        if photo is not None:
            return photo
    return _fallback_icon(size=size, bg=bg)


# Position the custom dropdown in native Windows screen coordinates. Tk's
# virtual-screen geometry offsets can differ from window coordinates on a
# secondary monitor (especially with mixed DPI or negative monitor origins).
class _MONITORINFO(C.Structure):
    _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT),
                ('rcWork', W.RECT), ('dwFlags', W.DWORD)]

U.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
U.GetWindowRect.restype = W.BOOL
U.GetAncestor.argtypes = [W.HWND, W.UINT]
U.GetAncestor.restype = W.HWND
U.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
U.MonitorFromWindow.restype = W.HANDLE
U.GetMonitorInfoW.argtypes = [W.HANDLE, C.POINTER(_MONITORINFO)]
U.GetMonitorInfoW.restype = W.BOOL
U.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
U.SetWindowPos.restype = W.BOOL


def dropdown_bounds(anchor, work, desired_height):
    left, top, right, bottom = anchor
    wl, wt, wr, wb = work
    width = max(1, min(right-left, wr-wl))
    x = max(wl, min(left, wr-width))
    below = max(0, wb-max(bottom, wt))
    above = max(0, min(top, wb)-wt)
    if below >= desired_height or below >= above:
        height = max(1, min(desired_height, below or wb-wt))
        y = bottom
    else:
        height = max(1, min(desired_height, above or wb-wt))
        y = top-height
    y = max(wt, min(y, wb-height))
    return x, y, width, height


def place_window_dropdown(selector, popup, height):
    anchor_hwnd = selector.winfo_id()
    rect = W.RECT()
    if not U.GetWindowRect(anchor_hwnd, C.byref(rect)):
        return False
    mi = _MONITORINFO(); mi.cbSize = C.sizeof(mi)
    mon = U.MonitorFromWindow(anchor_hwnd, 2)  # nearest monitor
    if not mon or not U.GetMonitorInfoW(mon, C.byref(mi)):
        return False
    a = (rect.left, rect.top, rect.right, rect.bottom)
    r = mi.rcWork
    pos = dropdown_bounds(a, (r.left,r.top,r.right,r.bottom), height)
    # Tk toplevels have a native wrapper; move that wrapper rather than the
    # interior client HWND. SetWindowPos accepts signed absolute positions.
    hwnd = U.GetAncestor(popup.winfo_id(), 2) or popup.winfo_id()
    return bool(U.SetWindowPos(hwnd, None, *pos, 0x0010 | 0x0004 | 0x0200))


class IconWindowSelector(ttk.Frame):
    def __init__(self, master, postcommand=None, width=72, **kwargs):
        super().__init__(master, **kwargs)
        self.postcommand = postcommand
        self.targets = []
        self.index = -1
        self.state = 'readonly'
        self.popup = None
        self.popup_inner = None
        self.icon_cache = {}
        self.row_widgets = []
        self.display_text = tk.StringVar(value='')
        self.display_icon = _fallback_icon(16)
        self.columnconfigure(0, weight=1)
        self.display = tk.Button(self, textvariable=self.display_text, image=self.display_icon, compound='left', anchor='w', padx=6, relief='sunken', bd=1, font=('Segoe UI', 10), bg='white', fg='black', disabledforeground='#6b7280', command=self.toggle_popup)
        self.display.grid(row=0, column=0, sticky='ew')
        self.arrow = tk.Button(self, text='▾', width=2, relief='raised', bd=1, font=('Segoe UI', 9), bg='#f3f4f6', command=self.toggle_popup)
        self.arrow.grid(row=0, column=1, sticky='ns')
        self.bind('<Destroy>', lambda e: self.close_popup() if e.widget is self else None)
        self.bind('<Unmap>', lambda e: self.close_popup() if e.widget is self else None)
        owner = self.winfo_toplevel()
        owner.bind('<Configure>', self._owner_configured, add='+')
        for control in (self.display,self.arrow):
            control.bind('<Down>', lambda e: (self.open_popup(), 'break')[1])
            control.bind('<Alt-Down>', lambda e: (self.open_popup(), 'break')[1])

    def _icon_for(self, target, background='#ffffff'):
        key = (target[0], target[1], target[3] if len(target) > 3 else '', background)
        icon = self.icon_cache.get(key)
        if icon is None:
            exe_path = target[3] if len(target) > 3 else ''
            try:
                icon = _photo_from_window(target[0], exe_path, 16, background, own_window=target[1]==os.getpid(), title=target[2])
            except Exception:
                rgb = tuple(int(background[i:i+2], 16) for i in (1, 3, 5)) if isinstance(background, str) and background.startswith('#') and len(background) == 7 else (255, 255, 255)
                icon = _fallback_icon(16, bg=rgb)
            self.icon_cache[key] = icon
        return icon

    def _update_display(self):
        if 0 <= self.index < len(self.targets):
            target = self.targets[self.index]
            self.display_text.set('  ' + target[2] + f'  (window {target[0]:X})')
            self.display_icon = self._icon_for(target, '#ffffff')
            self.display.configure(image=self.display_icon)
        else:
            self.display_text.set('')
            self.display_icon = _fallback_icon(16)
            self.display.configure(image=self.display_icon)

    def set_targets(self, targets):
        self.targets = list(targets)
        live = {tuple(t[:2]) for t in self.targets}
        self.icon_cache = {k:v for k,v in self.icon_cache.items() if k[:2] in live}
        if self.index >= len(self.targets):
            self.index = -1
        self._update_display()
        if self.is_popup_open():
            self._build_popup_rows()

    def current(self, index=None):
        if index is None:
            return self.index
        if index is None or index < 0 or index >= len(self.targets):
            self.index = -1
        else:
            self.index = index
        self._update_display()

    def set(self, value):
        if value == '':
            self.index = -1
            self._update_display()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        state = kw.pop('state', None)
        if state is not None:
            self.state = state
            btn_state = 'disabled' if state == 'disabled' else 'normal'
            self.display.configure(state=btn_state)
            self.arrow.configure(state=btn_state)
            if state == 'disabled': self.close_popup()
        return super().configure(**kw)

    config = configure

    def is_popup_open(self):
        return bool(self.popup and self.popup.winfo_exists())

    def toggle_popup(self):
        if self.state == 'disabled':
            return
        if self.is_popup_open():
            self.close_popup()
        else:
            self.open_popup()

    def open_popup(self):
        if self.state == 'disabled' or self.is_popup_open(): return
        if self.postcommand: self.postcommand()
        if not self.winfo_ismapped(): return
        self.icon_cache.clear()
        self._update_display()
        popup = self.popup = tk.Toplevel(self)
        popup.withdraw()
        popup.overrideredirect(True)
        # A transient override-redirect window can lose focus immediately on
        # Windows. Use a local grab instead of closing on focus events.
        popup.configure(bg='#374151')
        self.update_idletasks()
        width = max(1, self.winfo_width())
        height = min(max(32, len(self.targets)*25+4), 275)
        # Size the popup first; use native placement after it is mapped.
        popup.geometry(f'{width}x{height}')
        outer = ttk.Frame(popup, padding=1); outer.pack(fill='both', expand=True)
        style=ttk.Style(self)
        style.configure('AppSelector.Treeview', rowheight=25, background='white', fieldbackground='white', foreground='black', font=('Segoe UI',10))
        style.map('AppSelector.Treeview',background=[('selected','#2563eb')],foreground=[('selected','white')])
        tree = self.popup_inner = ttk.Treeview(outer, show='tree', selectmode='browse', style='AppSelector.Treeview', takefocus=True)
        tree.column('#0',stretch=True,width=max(50,width-22),minwidth=10)
        tree.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(outer,orient='vertical',command=tree.yview)
        scroll.pack(side='right',fill='y'); tree.configure(yscrollcommand=scroll.set)
        self._build_popup_rows()
        tree.bind('<<TreeviewSelect>>', self._on_tree_select)
        tree.bind('<ButtonRelease-1>', self._row_click)
        tree.bind('<Return>', self._choose_focused)
        tree.bind('<space>', self._choose_focused)
        popup.bind('<Escape>', lambda e: (self.close_popup(), 'break')[1])
        popup.bind('<ButtonPress-1>', self._outside_click, add='+')
        popup.protocol('WM_DELETE_WINDOW', self.close_popup)
        try:
            popup.deiconify(); popup.update_idletasks(); popup.lift()
            popup.wait_visibility() if not popup.winfo_viewable() else None
            if not place_window_dropdown(self, popup, height):
                x = self.winfo_rootx(); y = self.winfo_rooty()+self.winfo_height()
                popup.geometry(f'{width}x{height}+{x}+{y}')
            popup.grab_set(); tree.focus_force()
        except tk.TclError:
            self.close_popup()

    def _owner_configured(self,event):
        if event.widget is self.winfo_toplevel() and self.is_popup_open():
            self.close_popup()

    def _outside_click(self,event):
        popup=self.popup
        if not self.is_popup_open(): return
        x,y=event.x_root,event.y_root
        if not (popup.winfo_rootx() <= x < popup.winfo_rootx()+popup.winfo_width() and popup.winfo_rooty() <= y < popup.winfo_rooty()+popup.winfo_height()):
            self.close_popup(); return 'break'

    def _build_popup_rows(self):
        if not self.is_popup_open() or self.popup_inner is None: return
        tree=self.popup_inner
        tree.delete(*tree.get_children())
        for i,target in enumerate(self.targets):
            tree.insert('', 'end', iid=str(i), text=f'  {target[2]}  (window {target[0]:X})', image=self._icon_for(target, '#ffffff'))
        if self.targets:
            row=str(self.index if 0<=self.index<len(self.targets) else 0)
            tree.selection_set(row); tree.focus(row); tree.see(row)
            self._refresh_tree_icons()
        else: tree.insert('', 'end', iid='empty', text='No open applications found')


    def _refresh_tree_icons(self):
        if not self.is_popup_open() or self.popup_inner is None: return
        tree=self.popup_inner
        selected=set(tree.selection())
        for i,target in enumerate(self.targets):
            iid=str(i)
            bg='#2563eb' if iid in selected else '#ffffff'
            try: tree.item(iid, image=self._icon_for(target, bg))
            except tk.TclError: pass

    def _on_tree_select(self,event=None):
        self._refresh_tree_icons()

    def _row_click(self,event):
        if not self.is_popup_open(): return
        row=self.popup_inner.identify_row(event.y)
        if row.isdigit(): self._select(int(row)); return 'break'

    def _choose_focused(self,event=None):
        if not self.is_popup_open(): return 'break'
        row=self.popup_inner.focus()
        if row.isdigit(): self._select(int(row))
        return 'break'

    def _select(self,index):
        if not 0<=index<len(self.targets): return
        self.index=index; self._update_display(); self.close_popup()
        self.event_generate('<<ComboboxSelected>>')

    def close_popup(self):
        popup=self.popup
        self.popup=None; self.popup_inner=None
        if popup is not None:
            try:
                if popup.grab_current()==popup: popup.grab_release()
                if popup.winfo_exists(): popup.destroy()
            except tk.TclError: pass


class Hotkeys(threading.Thread):
    def __init__(self, events):
        super().__init__(daemon=True)
        self.events=events; self.commands=queue.Queue(); self.current={}
        # Windows IDs belong to physical shortcuts, not their logical actions.
        self.registered={}; self.shared={}; self.next_id=1
        self.start()
    def release(self,key):
        if key in self.shared:
            del self.shared[key]
            return
        ident=self.registered[key]
        if U.UnregisterHotKey(None,ident) or C.get_last_error()==1419:
            del self.registered[key]
    def unregister(self):
        for key in list(self.registered)+list(self.shared): self.release(key)
        self.current={}
    def update(self,mapping):
        if mapping==self.current: return None
        desired={spec[:2]:spec for _,spec in physical_bindings(mapping)}
        added=[]
        # Keep every existing working key until all new registrations succeed.
        for key,spec in desired.items():
            if key in self.registered or key in self.shared: continue
            if self.next_id>0xBFFF:
                for k in added: self.release(k)
                return 'Shortcut registration limit reached. Restart App Recorder.'
            ident=self.next_id; self.next_id+=1
            if not U.RegisterHotKey(None,ident,*key):
                err=C.get_last_error()
                if err==1409:
                    # Observe only this explicitly configured shortcut, without
                    # taking ownership, intercepting input or reading other keys.
                    self.shared[key]=bool(U.GetAsyncKeyState(key[1]) & 0x8000)
                    added.append(key)
                    continue
                for k in added: self.release(k)
                return f'{spec[2]} is unavailable (Windows error {err}).'
            self.registered[key]=ident; added.append(key)
        self.current=mapping.copy()
        for key in list(self.registered)+list(self.shared):
            if key not in desired: self.release(key)
        return None
    def action(self,ident):
        for i,spec in physical_bindings(self.current):
            if self.registered.get(spec[:2])==ident: return spec[:2],spec[2]
        return None
    def poll_shared(self):
        if not self.shared: return
        desired={spec[:2]:spec for _,spec in physical_bindings(self.current)}
        mods=sum(bit for bit,vks in [(2,(17,)),(1,(18,)),(4,(16,)),(8,(91,92))]
                 if any(U.GetAsyncKeyState(vk)&0x8000 for vk in vks))
        for key,was_down in list(self.shared.items()):
            down=bool(U.GetAsyncKeyState(key[1])&0x8000)
            self.shared[key]=down
            if down and not was_down and key in desired and mods==(key[0]&15):
                self.events.put(('hotkey',key,desired[key][2]))
    def run(self):
        msg=W.MSG()
        # Create the thread's Windows message queue before registering shortcuts.
        U.PeekMessageW(C.byref(msg), None, 0, 0, 0)
        try:
            while True:
                try:
                    command, mapping = self.commands.get(timeout=.01 if self.shared else .025)
                    if command=='quit': break
                    if command=='sync':
                        desired,reply=mapping
                        failure=self.update(desired)
                        reply.put((self.current.copy(),failure,tuple(self.shared)))
                    else:
                        failure=self.update(mapping)
                        self.events.put(('keys',self.current.copy(),failure))
                except queue.Empty: pass
                while U.PeekMessageW(C.byref(msg), None, 0x0312, 0x0312, 1):
                    action=self.action(int(msg.wParam))
                    if action is not None: self.events.put(('hotkey',*action))
                self.poll_shared()
        finally:
            self.unregister()

def profile_keys(profile):
    return {i:parse_key(profile[k]) for i,k in [(1,'toggle'),(2,'stop')] if profile.get(k)}

def enabled_bindings(data):
    mapping={}
    for name,profile in data.items():
        if profile.get('enabled',False):
            for action,spec in profile_keys(profile).items(): mapping[(name,action)]=spec
    return mapping

def matching_actions(mapping,key):
    # A shared key toggles each enabled profile once, independently.
    result={}
    for (name,action),spec in sorted(mapping.items()):
        if spec[:2]==key and name not in result: result[name]=action
    return result

class SessionEvents:
    def __init__(self,events,name): self.events=events; self.name=name
    def put(self,event): self.events.put(('session',self.name,event))

class Recording(threading.Thread):
    def __init__(self, target, fps, folder, events, moment_limit=None):
        super().__init__(daemon=False); self.target=target; self.fps=fps; self.folder=Path(folder); self.events=events
        self.moment_limit=moment_limit
        self.stop_requested=threading.Event(); self.closed=threading.Event(); self.lock=threading.Lock(); self.latest=None; self.last_frame=0; self.stop_at=None; self.closed_at=None
    def stop(self):
        if self.stop_at is None:self.stop_at=time.monotonic()
        self.stop_requested.set()
    def run(self):
        # Retain the proven Windows Graphics Capture path. Capture audio independently.
        self.run_video_only()

    def run_video_only(self,audio_warning=None):
        control=None; writer=None; path=None; count=0; error=None; started=None; size=None; last_warning=False; track=None; audio_status=None; video_epoch=None; max_lag=0.; slots=[]; final_count=0; timing_warning=None
        try:
            hwnd,pid,title=self.target[:3]
            actual=W.DWORD(); U.GetWindowThreadProcessId(hwnd,C.byref(actual))
            if not U.IsWindow(hwnd) or actual.value!=pid: raise RuntimeError('Selected window has closed. Select an open application again.')
            self.folder.mkdir(parents=True,exist_ok=True)
            stem=re.sub(r'[^\w .-]','_',title).strip(' .')[:65] or 'Application'
            path=self.folder / (datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')+'_'+stem+'.mp4')
            capture=WindowsCapture(window_hwnd=hwnd)
            @capture.event
            def on_frame_arrived(frame, capture_control):
                if self.stop_requested.is_set():
                    capture_control.stop(); return
                now=time.monotonic()
                if now-self.last_frame < .75/self.fps: return
                img=cv2.cvtColor(frame.frame_buffer,cv2.COLOR_BGRA2BGR)
                with self.lock:
                    self.latest=img; self.last_frame=now
            @capture.event
            def on_closed():
                self.closed_at=time.monotonic(); self.closed.set()
            control=capture.start_free_threaded()
            deadline=time.monotonic()+10
            while not self.stop_requested.is_set() and not self.closed.is_set() and not control.is_finished():
                with self.lock: img=self.latest
                if img is not None: break
                if time.monotonic()>deadline: raise RuntimeError('No frames received. Restore the selected window and try again.')
                self.stop_requested.wait(.025)
            if self.stop_requested.is_set(): return
            if self.closed.is_set() or control.is_finished(): raise RuntimeError('Selected window stopped capture before a frame arrived.')
            h,w=img.shape[:2]; size=(w-w%2,h-h%2)
            if min(size)<2: raise RuntimeError('Selected window is too small.')
            writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),self.fps,size)
            if not writer.isOpened(): raise RuntimeError('Could not open MP4 encoder or output file.')
            started=time.monotonic()
            try:
                from process_audio import ProcessTrack
                track=ProcessTrack(pid,path.with_suffix('.audio.pcm'),started)
                track.start()
                audio_status='Waiting for audio from selected application…'
            except Exception as exc:
                logging.exception('Application audio startup failed for PID %s; Windows %s',pid,sys.getwindowsversion())
                audio_warning='Application audio unavailable: '+str(exc)
                audio_status=audio_warning
            # Start video after audio setup; discard startup offset via epoch alignment below.
            tick=time.monotonic()
            if track and track.file is not None:
                # Audio may already contain samples during setup; preserve them and account
                # for that lead in the final mux.
                track.video_lead=max(0.,tick-started)
            started=tick; video_epoch=tick
            self.events.put(('recording',started,str(path)))
            self.events.put(('warning',audio_status or ''))
            audio_seen=False
            while not self.stop_requested.is_set() and not self.closed.is_set() and not control.is_finished():
                now=time.monotonic()
                if track is not None and track.peak >= 0.0001 and not audio_seen:
                    audio_seen=True; audio_status='Receiving selected application audio.'; self.events.put(('warning',audio_status))
                if now<tick:
                    self.stop_requested.wait(min(.05,tick-now)); continue
                max_lag=max(max_lag,now-tick)
                with self.lock: img=self.latest; age=now-self.last_frame
                if age>2 and not last_warning: self.events.put(('warning','No new frames: window may be minimized or unchanged.')); last_warning=True
                elif age<=2 and last_warning: self.events.put(('warning',audio_status or audio_warning or '')); last_warning=False
                if img.shape[1::-1]!=size: img=cv2.resize(img,size,interpolation=cv2.INTER_AREA)
                # Map each encoded sample to its actual real-time frame slot.
                # Do not compress time or rebase the recording when encoding is slow.
                slot=0 if not slots else max(slots[-1]+1,frame_slot(now-video_epoch,self.fps))
                writer.write(img); slots.append(slot); count+=1
                tick=video_epoch+(slot+1)/self.fps
        except Exception as exc:
            error=str(exc); traceback.print_exc()
        finally:
            if video_epoch is not None:
                end=min(t for t in (time.monotonic(),self.stop_at,self.closed_at) if t is not None)
                wall=max(0.,end-video_epoch)
                final_count=output_count(wall,self.fps,slots)
                logging.info('SYNC video: fps=%s frames=%s raw_duration=%.3fs wall_duration=%.3fs target_frames=%s missed_slots=%s max_encoder_lag=%.3fs',self.fps,count,count/self.fps,wall,final_count,final_count-count,max_lag)
            if track is not None: track.finish(final_count/self.fps)
            if writer is not None: writer.release()
            if control is not None:
                try:
                    if not control.is_finished(): control.stop()
                except Exception as exc:
                    if not self.stop_requested.is_set(): error=error or str(exc)
            saved=None
            if path is not None:
                if count and path.exists() and path.stat().st_size>0:
                    saved=str(path)
                    if final_count>count:
                        try:
                            restore_elapsed_video(path,self.fps,slots,final_count)
                            count=final_count
                        except Exception as exc:
                            logging.exception('Video timing repair failed')
                            timing_warning='Could not restore real-time video duration: '+str(exc)
                    if track is not None and track.frames and not timing_warning:
                        try:
                            from process_audio import mux_process_audio
                            audio_status=mux_process_audio(path,track,count/self.fps)
                        except Exception as exc:
                            logging.exception('Audio mux failed')
                            audio_status='Audio unavailable: '+str(exc)
                    elif timing_warning:
                        audio_status=timing_warning+'; raw audio retained separately for recovery.'
                    elif not audio_warning:
                        audio_status='No audio samples received from selected application.'
                    if track is not None and track.error:
                        audio_status=(audio_status or '')+' Capture warning: '+track.error
                    if self.moment_limit is not None:
                        try:
                            if limit_recording(path,self.moment_limit):
                                audio_status=(audio_status or '')+f' Save a Moment: kept last {self.moment_limit}s.'
                        except Exception as exc:
                            logging.exception('Save a Moment failed; full recording retained')
                            audio_status=(audio_status or '')+' Save a Moment failed; full recording kept: '+str(exc)
                elif path.exists():
                    try: path.unlink()
                    except OSError: pass
            if track is not None and not timing_warning: track.path.unlink(missing_ok=True)
            logging.info('Recording finished: %s; %s',saved,error or audio_status or audio_warning)
            self.events.put(('done',saved,error or audio_status or audio_warning))

class App:
    def __init__(self, root):
        self.root=root; self.cfg=load_config(); self.events=queue.Queue(); self.worker=None; self.started=None; self.targets=[]; self.closing=False; self.active={}; self.bound={}; self.shared_keys=(); self.sessions={}; self.session_state={}; self.profile_toggles={}; self.profile_labels={}; self.profiles={}; 
        root.title('App Recorder')
        work=W.RECT()
        if U.SystemParametersInfoW(0x0030,0,C.byref(work),0):
            sw,sh=work.right-work.left,work.bottom-work.top; sx,sy=work.left,work.top
        else: sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()-40; sx=sy=0
        w,h=read_size(BASE/'window-size.json',(sw,sh))
        root.geometry(f'{w}x{h}+{max(0,sx+16)}+{max(0,sy+16)}'); root.minsize(min(960,w),min(630,h))
        root.configure(bg='#111827'); style=ttk.Style(root); style.theme_use('clam')
        install_jump_scroll(root)
        style.configure('.',font=('Segoe UI',10)); style.configure('TFrame',background='#111827'); style.configure('TLabel',background='#111827',foreground='#e5e7eb'); style.configure('TButton',padding=8); style.configure('TEntry',padding=5); style.configure('TCombobox',padding=5)
        style.configure('Title.TLabel',font=('Segoe UI',23,'bold'),foreground='#ffffff'); style.configure('Hint.TLabel',foreground='#9ca3af'); style.configure('Status.TLabel',font=('Segoe UI',15,'bold'),foreground='#78dba8'); style.configure('Record.TButton',font=('Segoe UI',12,'bold'),padding=10)
        self.host=ttk.Frame(root,padding=22); self.host.pack(fill='both',expand=True)
        # Pages occupy the same fixed client area; their requested sizes never
        # propagate to the outer window during navigation.
        self.host.pack_propagate(False)
        self._gallery_after=None; self._navigation_busy=False
        self.page='menu'; self.naming_save=False; self.profile_name=None; self.pending_name=None; self.loaded_target=''; self.loading_failed=False; self.applying_keys=False; self.suppress_vk=None
        self.home=ttk.Frame(self.host)
        self.home.columnconfigure(0,weight=1)
        ttk.Label(self.home,text='App Recorder',style='Title.TLabel').grid(row=0,column=0,sticky='w')
        ttk.Label(self.home,text='Main menu',style='Hint.TLabel').grid(row=1,column=0,sticky='w',pady=(2,20))
        menu=ttk.Frame(self.home); menu.grid(row=2,column=0,sticky='ew'); menu.columnconfigure(0,weight=1); menu.columnconfigure(1,weight=1)
        ttk.Button(menu,text='New Save',command=self.new_save).grid(row=0,column=0,sticky='ew',padx=(0,4))
        ttk.Button(menu,text='Edit Saves',command=self.edit_saves).grid(row=0,column=1,sticky='ew',padx=(4,0))
        ttk.Label(self.home,text='Create or manage saved settings.',style='Hint.TLabel',wraplength=400).grid(row=3,column=0,sticky='w',pady=(6,18))
        self.save_buttons=ttk.Frame(self.home); self.save_buttons.grid(row=4,column=0,sticky='ew'); self.save_buttons.columnconfigure(0,weight=1)
        style.configure('Profile.TButton',padding=(8,10),font=('Segoe UI',10))
        self.home_info=tk.StringVar(value='')
        ttk.Label(self.home,textvariable=self.home_info,style='Hint.TLabel',wraplength=400).grid(row=5,column=0,sticky='w',pady=(14,0))
        self.shell=shell=ttk.Frame(self.host); shell.columnconfigure(0,weight=1); shell.rowconfigure(0,weight=1)
        outer=ttk.Frame(shell); outer.grid(row=0,column=0,sticky='nsew'); outer.columnconfigure(0,weight=1)
        self.gallery=Gallery(shell, changed=self.refresh_gallery, active=lambda: bool(self.sessions)); self.gallery.grid(row=0,column=1,sticky='nsew'); self.gallery.grid_remove()
        self.show_saves=bool(self.cfg.get('show_saves',True)); self.manager=None; self.pending_profile=None
        ttk.Label(outer,text='App Recorder',style='Title.TLabel').grid(row=0,column=0,sticky='w')
        ttk.Label(outer,text='Capture one window. Nothing else on your desktop.',style='Hint.TLabel').grid(row=1,column=0,sticky='w',pady=(0,16))
        nav=ttk.Frame(outer); nav.grid(row=2,column=0,sticky='ew',pady=(0,12)); nav.columnconfigure(0,weight=1)
        self.back_button=ttk.Button(nav,text='‹ Main menu',command=self.show_menu); self.back_button.grid(row=0,column=0,sticky='w')
        self.preview_toggle=tk.Button(nav,text='',width=15,relief='flat',bd=0,font=('Segoe UI',10,'bold'),cursor='hand2',command=self.toggle_gallery)
        self.preview_toggle.grid(row=0,column=1,sticky='ns',padx=(8,0))
        ttk.Label(outer,text='1. Select an application window').grid(row=3,column=0,sticky='w')
        frame=ttk.Frame(outer); frame.grid(row=4,column=0,sticky='ew',pady=(5,14)); frame.columnconfigure(0,weight=1)
        self.combo=IconWindowSelector(frame,postcommand=self.refresh); self.combo.grid(row=0,column=0,sticky='ew')
        ttk.Label(outer,text='2. Recording hotkeys — click a box, then press your key').grid(row=5,column=0,sticky='w')
        keys=ttk.Frame(outer); keys.grid(row=6,column=0,sticky='ew',pady=(5,3)); keys.columnconfigure(1,weight=1)
        self.key_vars={1:tk.StringVar(value=self.cfg['toggle']),2:tk.StringVar(value=self.cfg['stop'])}; self.key_entries={}
        for row,i,label in [(0,1,'Start / stop recording'),(1,2,'Stop recording only')]:
            ttk.Label(keys,text=label).grid(row=row,column=0,sticky='w',padx=(0,12),pady=3)
            entry=ttk.Entry(keys,textvariable=self.key_vars[i],width=18,state='readonly'); entry.grid(row=row,column=1,sticky='ew',pady=3); self.key_entries[i]=entry
            entry.bind('<Button-1>',lambda event, n=i:self.focus_hotkey(n))
            entry.bind('<KeyPress>',lambda event, n=i:self.capture_hotkey(n,event))
            entry.bind('<Button-3>',lambda event, n=i:self.clear_hotkey(n))
            entry.bind('<FocusIn>',lambda event:self.key_hint.set('Press a key or combination. Right-click to clear.'))
            entry.bind('<FocusOut>',lambda event:self.key_hint.set('Click a hotkey box and press a key. Changes save automatically.'))
        self.key_hint=tk.StringVar(value='Click a hotkey box and press a key. Changes save automatically.')
        ttk.Label(keys,textvariable=self.key_hint,style='Hint.TLabel',wraplength=620).grid(row=2,column=0,columnspan=2,sticky='w',pady=(3,0))
        self.current=tk.StringVar(value='Active hotkeys: registering…'); ttk.Label(outer,textvariable=self.current,wraplength=645,style='Hint.TLabel').grid(row=7,column=0,sticky='w',pady=(1,12))
        options=ttk.Frame(outer); options.grid(row=8,column=0,sticky='ew'); options.columnconfigure(1,weight=1)
        ttk.Label(options,text='Save to').grid(row=0,column=0,sticky='w',padx=(0,10)); self.folder=tk.StringVar(value=self.cfg['folder']); self.folder_entry=ttk.Entry(options,textvariable=self.folder); self.folder_entry.grid(row=0,column=1,sticky='ew'); self.browse_button=ttk.Button(options,text='Browse',command=self.browse); self.browse_button.grid(row=0,column=2,padx=6); ttk.Button(options,text='Open folder',command=self.open_folder).grid(row=0,column=3)
        ttk.Label(options,text='Frame rate').grid(row=1,column=0,sticky='w',pady=8); self.fps=tk.StringVar(value=self.cfg['fps']); self.fps_display=tk.StringVar(value=self.fps.get()); self.fps_box=ttk.Combobox(options,textvariable=self.fps_display,state='readonly',width=12); self.fps_box.grid(row=1,column=1,sticky='w',pady=8); self.sync_fps_box()
        self.moment_on=bool(self.cfg.get('moment_enabled',False)); self.moment_length=moment_seconds(self.cfg)
        ttk.Label(options,text='Save a Moment').grid(row=2,column=0,sticky='w',padx=(0,10),pady=(0,6))
        moment_controls=ttk.Frame(options); moment_controls.grid(row=2,column=1,columnspan=3,sticky='w',pady=(0,6))
        self.moment_button=tk.Button(moment_controls,width=7,bd=0,relief='flat',font=('Segoe UI',10,'bold'),fg='white',command=self.toggle_moment); self.moment_button.pack(side='left')
        self.moment_display=tk.StringVar(); self.moment_duration=ttk.Combobox(moment_controls,textvariable=self.moment_display,state='readonly',width=16); self.moment_duration.pack(side='left',padx=(8,0))
        self.moment_duration.bind('<<ComboboxSelected>>',self.choose_moment_duration)
        self.sync_moment()
        self.status=tk.StringVar(value='Ready'); self.status_label=ttk.Label(outer,textvariable=self.status,style='Status.TLabel'); self.status_label.grid(row=9,column=0,sticky='w',pady=(10,3))
        self.detail=tk.StringVar(value='Choose an application to record its video and audio only.'); ttk.Label(outer,textvariable=self.detail,style='Hint.TLabel',wraplength=650).grid(row=10,column=0,sticky='w')
        self.warning=tk.StringVar(); ttk.Label(outer,textvariable=self.warning,style='Hint.TLabel',wraplength=650).grid(row=11,column=0,sticky='w')
        buttons=ttk.Frame(outer); buttons.grid(row=12,column=0,sticky='ew',pady=(15,0)); buttons.columnconfigure(0,weight=1); buttons.columnconfigure(1,weight=1)
        self.start_btn=ttk.Button(buttons,text='Start recording',style='Record.TButton',command=self.toggle); self.start_btn.grid(row=0,column=0,sticky='ew',padx=(0,5)); self.stop_btn=ttk.Button(buttons,text='Stop and save',command=self.stop,state='disabled'); self.stop_btn.grid(row=0,column=1,sticky='ew',padx=(5,0))
        self.hotkeys=Hotkeys(self.events); root.update_idletasks(); self.show_menu(); root.protocol('WM_DELETE_WINDOW',self.close); root.after(50,self.poll)
        self.folder_entry.bind('<FocusOut>',lambda e:self.settings_changed())
        self.combo.bind('<<ComboboxSelected>>',lambda e:self.settings_changed())
        self.fps_box.bind('<<ComboboxSelected>>',self.select_fps)
        root.after(5000,self.auto_refresh)
        self.window_scale=WindowScale(self,BASE/'window-size.json')
        self.gallery.layout_busy=self.window_scale.interacting
    def main_window_handle(self):
        # EnumWindows returns the top-level wrapper, not Tk's inner HWND.
        hwnd=self.root.winfo_id()
        return U.GetAncestor(hwnd, 2) or hwnd
    def refresh(self,force=False):
        # Never replace the selected target while a recording is in progress.
        if (self.worker and not force) or self.closing: return
        index=self.combo.current()
        old=self.targets[index][:2] if 0<=index<len(self.targets) else None
        targets=windows(self.main_window_handle())
        if targets==self.targets: return
        self.targets=targets
        self.combo.set_targets(targets)
        self.combo.set('')
        for i,x in enumerate(targets):
            if x[:2]==old: self.combo.current(i); break
    def auto_refresh(self):
        if self.closing: return
        try:
            if self.page=='recorder' and not self.worker:
                # Do not rearrange rows while the user is selecting from an open list.
                if not self.combo.is_popup_open() and not self.window_scale.interacting():
                    self.refresh()
        finally:
            if not self.closing: self.root.after(5000,self.auto_refresh)
    def _present_page(self, page):
        # Map the ready page before unmapping the old one. No intermediate
        # geometry flush, forced redraw, window resize, or blank page.
        shown, hidden = (self.home,self.shell) if page=='menu' else (self.shell,self.home)
        shown.place(x=0,y=0,relwidth=1,relheight=1,bordermode='inside')
        shown.lift()
        hidden.place_forget()
        if hasattr(self,'window_scale'): self.window_scale.refresh_widgets()

    def _cancel_gallery_refresh(self):
        if self._gallery_after is not None:
            self.root.after_cancel(self._gallery_after)
            self._gallery_after=None

    def _schedule_gallery_refresh(self):
        self._cancel_gallery_refresh()
        if self.page!='recorder' or not self.show_saves or self.worker: return
        # Give Tk a paint cycle before any filesystem or thumbnail work.
        def run():
            self._gallery_after=None
            self.refresh_gallery()
        self._gallery_after=self.root.after(60,run)

    def show_menu(self):
        if self.pending_profile is not None or self.applying_keys or self._navigation_busy: return
        self._navigation_busy=True
        try:
            if self.page=='recorder' and not self.persist_open_profile(): return
            self.combo.close_popup()
            self._cancel_gallery_refresh()
            self.profile_name=None; self.worker=None; self.started=None; self.active={}
            self.page='menu'
            self.root.title('App Recorder')
            self.gallery.disable()  # retain decoded thumbnails for next visit
            self.refresh_save_buttons()
            self.save()
            self._present_page('menu')
            self.root.focus_set()
        finally:
            self._navigation_busy=False

    def show_recorder(self):
        if not self.profile_name: return
        self.page='recorder'
        self.root.title('App Recorder — '+self.profile_name)
        self._present_page('recorder')
        self.root.focus_set()
        self._schedule_gallery_refresh()

    def refresh_gallery(self):
        if self.page=='recorder' and self.show_saves and not self.worker:
            if hasattr(self,'window_scale') and self.window_scale.interacting():
                self._cancel_gallery_refresh()
                self._gallery_after=self.root.after(300,self._deferred_gallery_refresh)
                return
            self.gallery.refresh(self.folder.get())

    def _deferred_gallery_refresh(self):
        self._gallery_after=None
        self.refresh_gallery()

    def set_gallery(self,enabled,initial=False):
        self.show_saves=enabled
        self.preview_toggle.configure(text='Previews: On' if enabled else 'Previews: Off',bg='#1874ce' if enabled else '#4b5563',fg='white',activebackground='#2563a6',activeforeground='white')
        if enabled:
            self.gallery.prepare_folder(self.folder.get())
            self.gallery.enabled=True; self.gallery.grid()
        else:
            self._cancel_gallery_refresh(); self.gallery.disable(); self.gallery.grid_remove()
        if not initial: self.settings_changed()
    def toggle_gallery(self):
        self.set_gallery(not self.show_saves)
    def new_save(self):
        if self.naming_save or self.worker: return
        if self.manager is not None and self.manager.winfo_exists():
            self.manager.lift(); self.manager.focus_force(); return
        self.naming_save=True
        try:
            name=create_named_save(self,PROFILES,self.root)
            if name is not None:
                self.home_info.set(f'Settings saved: {name}'); self.refresh_save_buttons()
        finally:
            self.naming_save=False
    def refresh_save_buttons(self):
        try: data=read_profiles(PROFILES)
        except (OSError,ValueError) as exc:
            self.home_info.set(str(exc)); return
        self.profiles=data
        self.sync_profiles(data)
        names=list(data)[:MAX_SAVES]
        structure=(tuple(names),len(data)>MAX_SAVES)
        reuse=getattr(self,'_home_structure',None)==structure
        if not reuse:
            for widget in self.save_buttons.winfo_children(): widget.destroy()
            self.profile_toggles={}; self.profile_labels={}
            self._home_structure=structure
        if not data and not reuse:
            ttk.Label(self.save_buttons,text='No saves yet. Click New Save to create one.',style='Hint.TLabel').grid(row=0,column=0,sticky='w')
        for row,(name,p) in enumerate(list(data.items())[:MAX_SAVES]):
            label=f"{name}\nStart / stop: {p.get('toggle') or 'Not assigned'}   |   Stop only: {p.get('stop') or 'Not assigned'}"
            try:
                if p.get('toggle') and p.get('stop') and parse_key(p['toggle'])[:2]==parse_key(p['stop'])[:2]:
                    label=f"{name}\n{p['toggle']}: press once to start, again to stop"
            except (ValueError,TypeError,AttributeError): pass
            self.profile_labels[name]=label
            if not reuse:
                button=ttk.Button(self.save_buttons,text=label,style='Profile.TButton',command=lambda n=name:self.open_named_save(n))
                button.grid(row=row,column=0,sticky='ew',pady=(0,6))
                switch=tk.Button(self.save_buttons,width=8,bd=0,relief='flat',font=('Segoe UI',10,'bold'),fg='white',activeforeground='white',command=lambda n=name:self.toggle_profile(n))
                switch.grid(row=row,column=1,sticky='ns',padx=(6,0),pady=(0,6)); self.profile_toggles[name]=(switch,button)
            self.paint_profile(name)
        if self.shared_keys:
            self.home_info.set('Shared-key mode: other apps may also respond to the shortcut.')
        if len(data)>MAX_SAVES and not reuse:
            ttk.Label(self.save_buttons,text='Older extra saves are available in Edit Saves.',style='Hint.TLabel').grid(row=MAX_SAVES,column=0,sticky='w')
        if not reuse and hasattr(self,'window_scale') and self.page=='menu': self.window_scale.refresh_widgets()
    def open_named_save(self,name):
        if self.naming_save or self.pending_profile is not None: return
        if self.manager is not None and self.manager.winfo_exists():
            self.manager.lift(); return
        try:
            data=read_profiles(PROFILES)
            if name not in data: raise ValueError('This save no longer exists.')
            self.load_profile(data[name],name)
        except (OSError,ValueError) as exc:
            messagebox.showerror('Open save',str(exc),parent=self.root)
            self.refresh_save_buttons()
    def persist_open_profile(self,automatic=False):
        if not self.profile_name: return True
        try:
            data=read_profiles(PROFILES)
            if self.profile_name not in data: raise ValueError('The current save no longer exists.')
            p=self.profile_snapshot()
            if not p['target']: p['target']=self.loaded_target
            p={**data[self.profile_name],**p}
            updated={**data,self.profile_name:p}
            old_bound=self.bound.copy()
            error=self.bind_one(self.profile_name,p)
            if error: raise ValueError(error)
            try: write_profiles(PROFILES,updated)
            except OSError:
                self.rebind_map(old_bound); raise
            self.profiles=updated
            self.loaded_target=p.get('target','')
            return True
        except (OSError,ValueError) as exc:
            if automatic:
                self.warning.set('Settings could not be saved: '+str(exc))
                return False
            return messagebox.askyesno('Save settings',str(exc)+'\n\nLeave without saving these changes?',parent=self.root)
    def edit_saves(self):
        if self.sessions:
            self.home_info.set("Stop active recordings before editing saves."); return
        if self.manager is not None and self.manager.winfo_exists():
            self.manager.lift(); self.manager.focus_force(); return
        try: self.manager=ProfileManager(self,PROFILES)
        except (OSError,ValueError) as exc: messagebox.showerror('Edit Saves',str(exc))
    def profile_snapshot(self):
        if self.page=='menu':
            return dict(toggle=self.cfg.get('toggle',''),stop=self.cfg.get('stop',''),fps=self.cfg.get('fps','30'),folder=self.cfg.get('folder',DEFAULT['folder']),show_saves=self.cfg.get('show_saves',True),target=self.cfg.get('target',''),enabled=False,moment_enabled=bool(self.cfg.get('moment_enabled',False)),moment_seconds=moment_seconds(self.cfg))
        mapping={i:parse_key(v.get()) for i,v in self.key_vars.items() if v.get().strip()}
        if not mapping: raise ValueError('Choose at least one hotkey.')
        i=self.combo.current(); target=self.targets[i] if 0<=i<len(self.targets) else None
        result=dict(toggle=mapping.get(1,('','',''))[2],stop=mapping.get(2,('','',''))[2],fps=self.fps.get(),folder=self.folder.get(),show_saves=self.show_saves,target=target[2] if target else self.loaded_target,moment_enabled=self.moment_on,moment_seconds=self.moment_length)
        if target: result.update(target_hwnd=target[0],target_pid=target[1])
        return result
    def load_profile(self,p,name):
        if self.page=='recorder' and self.profile_name!=name:
            if not self.persist_open_profile(): return
        valid_fps(p.get('fps'))
        if not isinstance(p.get('folder'),str) or not p['folder'].strip(): raise ValueError('This save has invalid folder settings.')
        if not profile_keys(p): raise ValueError('This save has invalid hotkeys.')
        self.finish_profile(p,name)
    def finish_profile(self,p,name,failed=False):
        self.loading_failed=False; self.profile_name=name; self.loaded_target=p.get('target','')
        self.worker=self.sessions.get(name); self.started=None; self.active=profile_keys(p)
        for i,k in [(1,'toggle'),(2,'stop')]: self.key_vars[i].set(p.get(k,''))
        self.moment_on=bool(p.get('moment_enabled',False)); self.moment_length=moment_seconds(p); self.sync_moment()
        self.fps.set(str(valid_fps(p['fps']))); self.sync_fps_box(); self.folder.set(p['folder']); self.refresh(force=True); self.combo.set('')
        i=self.find_target(self.targets,p)
        if i is not None: self.combo.current(i)
        self.set_gallery(bool(p.get('show_saves',True)),initial=True)
        self.warning.set(''); self.status.set('Ready')
        self.detail.set('Settings loaded.' if i is not None or not p.get('target') else 'Saved window not found uniquely; select the application again.')
        self.page='recorder'
        self.update_current(); self.update_session_ui(); self.save()
        self.show_recorder()
    def focus_hotkey(self,i):
        if not self.applying_keys:
            self.key_entries[i].focus_set()
        return 'break'
    def assign_hotkey(self,i,value):
        if self.applying_keys or self.worker: return
        old=self.key_vars[i].get()
        if value: self.suppress_vk=parse_key(value)[1]
        self.root.focus_set(); self.key_vars[i].set(value)
        if not any(v.get().strip() for v in self.key_vars.values()):
            self.key_vars[i].set(old); self.key_hint.set('Keep at least one shortcut assigned.'); return
        if not self.persist_open_profile(automatic=True):
            self.key_vars[i].set(old); self.key_hint.set('Shortcut not saved. Previous keys kept.'); return
        self.active=profile_keys(self.profiles[self.profile_name]); self.update_current(); self.save()
        self.key_hint.set('Hotkeys saved automatically.')
    def clear_hotkey(self,i):
        self.assign_hotkey(i,'')
        return 'break'
    def capture_hotkey(self,i,event):
        if self.applying_keys: return 'break'
        vk=int(event.keycode)
        if vk in MODIFIER_VKS:
            self.key_hint.set('Hold the modifier and press the main key.')
            return 'break'
        name=VK_NAMES.get(vk)
        if name:
            self.assign_hotkey(i,format_key(pressed_modifiers(),name))
        else:
            self.key_hint.set('This key is not supported. Try another key.')
        return 'break'
    def focused_hotkey(self):
        focused=self.root.focus_get()
        return next((i for i,entry in self.key_entries.items() if focused==entry),None)
    def sync_profiles(self,data):
        # A conflict in one saved profile must not disable unrelated profiles.
        desired={}
        for name,p in data.items():
            try: desired.update(enabled_bindings({name:p}))
            except (ValueError,TypeError,AttributeError) as exc: self.home_info.set(name+': '+str(exc))
        self.rebind_map({k:v for k,v in self.bound.items() if desired.get(k)==v})
        for name,p in data.items():
            if p.get('enabled',False): self.bind_one(name,p)
    def bind_one(self,name,p):
        try: new=enabled_bindings({name:p})
        except (ValueError,TypeError,AttributeError) as exc:
            self.home_info.set(str(exc)); return str(exc)
        return self.rebind_map({**{k:v for k,v in self.bound.items() if k[0]!=name},**new})
    def rebind_map(self,desired):
        if desired==self.bound: return None
        reply=queue.Queue(); self.hotkeys.commands.put(('sync',(desired,reply)))
        # RegisterHotKey runs on its own Windows message thread.
        try: self.bound,error,self.shared_keys=reply.get(timeout=3)
        except queue.Empty: error='Hotkey service did not respond. Restart App Recorder.'
        if error: self.home_info.set(error)
        return error
    def paint_profile(self,name):
        if name not in self.profile_toggles: return
        switch,button=self.profile_toggles[name]; p=self.profiles.get(name,{})
        try: expected=profile_keys(p) if p.get('enabled',False) else {}
        except (ValueError,TypeError,AttributeError): expected={}
        on=bool(expected) and all(self.bound.get((name,i))==spec for i,spec in expected.items())
        color='#16803c' if on else '#b91c1c'
        switch.configure(text='On' if on else 'Off',bg=color,activebackground=color)
        state=self.session_state.get(name,{}); suffix=state.get('status','')
        button.configure(text=self.profile_labels[name]+('\n'+suffix if suffix else ''))
    def toggle_profile(self,name):
        if self.closing: return
        if self.manager is not None and self.manager.winfo_exists():
            self.manager.lift(); return
        try:
            data=read_profiles(PROFILES); p=data.get(name)
            if p is None: return
            specs=profile_keys(p)
        except (OSError,ValueError,TypeError,AttributeError) as exc:
            self.home_info.set(str(exc)); return
        expected=specs if p.get('enabled',False) else {}
        on=bool(expected) and all(self.bound.get((name,i))==spec for i,spec in expected.items())
        updated={**data,name:{**p,'enabled':not on}}
        if not on and not specs: self.home_info.set('Set a hotkey first.'); return
        old_bound=self.bound.copy()
        error=self.bind_one(name,updated[name])
        if error: return
        try: write_profiles(PROFILES,updated)
        except OSError as exc:
            self.rebind_map(old_bound); self.home_info.set(str(exc)); return
        self.profiles=updated
        if on: self.stop_session(name)
        self.paint_profile(name); self.home_info.set(name+(' disabled.' if on else ' enabled.')+(' Shared-key mode: other apps may also respond.' if not on and any(spec[:2] in self.shared_keys for spec in specs.values()) else ''))
    def find_target(self,targets,p):
        for i,t in enumerate(targets):
            if t[:2]==(p.get('target_hwnd'),p.get('target_pid')) and t[2]==p.get('target'): return i
        return match_window(targets,p.get('target',''))
    def sync_fps_box(self):
        current = str(valid_fps(self.fps.get()))
        choices = list(FPS_PRESETS)
        if current not in choices:
            choices.append(current)
            choices.sort(key=int)
        self.fps_box.configure(values=(*choices, CUSTOM_FPS))
        self.fps_display.set(current)

    def select_fps(self, event=None):
        previous = self.fps.get()
        choice = self.fps_display.get()
        # Restore the numeric display before opening the modal dialog. Never
        # persist the Custom label, including if another callback runs.
        self.sync_fps_box()
        if self.page != 'recorder' or not self.profile_name or self.worker:
            return
        profile = self.profile_name
        if choice == CUSTOM_FPS:
            choice = simpledialog.askinteger('Custom frame rate',
                f'Enter FPS ({FPS_MIN}–{FPS_MAX}):', parent=self.root,
                initialvalue=int(previous), minvalue=FPS_MIN, maxvalue=FPS_MAX)
            if choice is None:
                return
        if self.page != 'recorder' or self.profile_name != profile or self.worker:
            return
        try: value = str(valid_fps(choice))
        except ValueError as exc:
            self.warning.set(str(exc)); return
        self.fps.set(value)
        self.sync_fps_box()
        if self.persist_open_profile(automatic=True):
            self.save(); self.refresh_gallery()
        else:
            self.fps.set(previous); self.sync_fps_box()

    def sync_moment(self):
        color='#16803c' if self.moment_on else '#b91c1c'
        self.moment_button.configure(text='On' if self.moment_on else 'Off',bg=color,activebackground=color,activeforeground='white')
        choices=sorted(set(MOMENT_PRESETS + (self.moment_length,)))
        self.moment_duration.configure(values=tuple(f'{n} seconds' for n in choices)+(CUSTOM_MOMENT,))
        self.moment_display.set(f'{self.moment_length} seconds')
    def toggle_moment(self):
        if self.worker or self.page!='recorder': return
        self.moment_on=not self.moment_on
        if not self.persist_open_profile(automatic=True): self.moment_on=not self.moment_on
        else: self.save()
        self.sync_moment()
    def choose_moment_duration(self,event=None):
        choice=self.moment_display.get()
        self.sync_moment()
        if self.worker or self.page!='recorder' or not self.profile_name: return
        profile=self.profile_name
        previous=self.moment_length
        if choice==CUSTOM_MOMENT:
            value=simpledialog.askinteger('Save a Moment','Clip duration (seconds):',parent=self.root,initialvalue=previous,minvalue=1,maxvalue=MAX_SECONDS)
            if value is None: return
        else:
            value=choice.removesuffix(' seconds')
        if self.worker or self.page!='recorder' or self.profile_name!=profile: return
        try: self.moment_length=valid_seconds(value)
        except ValueError as exc:
            self.warning.set(str(exc)); return
        if not self.persist_open_profile(automatic=True): self.moment_length=previous
        else: self.save()
        self.sync_moment()
    def settings_changed(self):
        if self.page=='recorder' and self.profile_name and not self.worker:
            self.persist_open_profile(automatic=True); self.save(); self.refresh_gallery()
    def update_current(self):
        name=self.profile_name; on=any(n==name for n,i in self.bound)
        prefix=('ACTIVE (shared): ' if any(spec[:2] in self.shared_keys for spec in self.active.values()) else 'ACTIVE: ') if on else 'HOTKEYS OFF: '
        if shared_hotkey(self.active): self.current.set(prefix+self.active[1][2]+' — press once to start, again to stop.')
        else: self.current.set(prefix+'Start/stop = '+self.active.get(1,('','','Not assigned'))[2]+'   |   Stop only = '+self.active.get(2,('','','Not assigned'))[2])
    def save(self):
        self.cfg.update(fps=self.fps.get(),folder=self.folder.get(),show_saves=self.show_saves,moment_enabled=self.moment_on,moment_seconds=self.moment_length)
        if self.page=='recorder' and self.profile_name:
            self.cfg.update(toggle=self.key_vars[1].get(),stop=self.key_vars[2].get(),target=self.loaded_target)
            i=self.combo.current()
            if 0<=i<len(self.targets): self.cfg['target']=self.targets[i][2]
        try: BASE.mkdir(parents=True,exist_ok=True); CONFIG.write_text(json.dumps(self.cfg,indent=2),encoding='utf8')
        except OSError: pass
    def browse(self):
        folder=filedialog.askdirectory(initialdir=self.folder.get() if Path(self.folder.get()).is_dir() else str(Path.home()))
        if folder: self.folder.set(folder); self.settings_changed()
    def open_folder(self):
        try: p=Path(self.folder.get()); p.mkdir(parents=True,exist_ok=True); os.startfile(p)
        except OSError as exc: messagebox.showerror('Output folder',str(exc))
    def lock_ui(self,recording):
        self.back_button.configure(state='normal')
        for entry in self.key_entries.values(): entry.configure(state='disabled' if recording else 'readonly')
        self.combo.configure(state='disabled' if recording else 'readonly'); self.fps_box.configure(state='disabled' if recording else 'readonly')
        self.moment_duration.configure(state='disabled' if recording else 'readonly')
        for widget in (self.folder_entry,self.browse_button,self.moment_button): widget.configure(state='disabled' if recording else 'normal')
        self.start_btn.configure(text='Stop recording' if recording else 'Start recording'); self.stop_btn.configure(state='normal' if recording else 'disabled')
    def toggle(self):
        if self.page!='recorder' or not self.profile_name: return
        name=self.profile_name
        if name in self.sessions: self.stop_session(name); return
        if self.persist_open_profile(automatic=True): self.start_session(name)
    def stop(self):
        if self.profile_name: self.stop_session(self.profile_name)
    def start_session(self,name):
        if self.closing or name in self.sessions or self.gallery.busy: return
        p=self.profiles.get(name)
        if not p: return
        try:
            targets=windows(self.main_window_handle()); i=self.find_target(targets,p)
            if i is None: raise ValueError('Select an open application in this save first.')
            fps=valid_fps(p['fps']); folder=p['folder']
            if not folder.strip(): raise ValueError('Choose a valid output folder.')
            worker=Recording(targets[i],fps,folder,SessionEvents(self.events,name),moment_seconds(p) if p.get('moment_enabled',False) else None)
            self.sessions[name]=worker; self.session_state[name]={'status':'Starting…','detail':targets[i][2]}
            try: worker.start()
            except Exception:
                self.sessions.pop(name,None); raise
        except Exception as exc:
            self.session_state[name]={'status':'Recording failed','detail':str(exc)}; self.home_info.set(name+': '+str(exc))
        self.paint_profile(name); self.update_session_ui()
    def stop_session(self,name):
        worker=self.sessions.get(name)
        if worker and not worker.stop_requested.is_set():
            worker.stop(); state=self.session_state.setdefault(name,{}); state['status']='Stopping / saving…'; state.pop('started',None)
            self.paint_profile(name); self.update_session_ui()
    def update_session_ui(self):
        if self.page!='recorder': return
        name=self.profile_name; self.worker=self.sessions.get(name); state=self.session_state.get(name,{})
        self.lock_ui(bool(self.worker)); self.start_btn.configure(state='normal')
        if self.worker and self.worker.stop_requested.is_set():
            self.start_btn.configure(state='disabled'); self.stop_btn.configure(state='disabled')
        if state:
            self.status.set(state.get('status','Ready')); self.detail.set(state.get('detail','')); self.warning.set(state.get('warning',''))
        self.started=state.get('started')
    def _status_color(self,color):
        if getattr(self,'_last_status_color',None)!=color:
            self.status_label.configure(foreground=color); self._last_status_color=color
    def poll(self):
        try:
            while True:
                event=self.events.get_nowait(); kind=event[0]
                if kind=='hotkey':
                    if self.closing or self.naming_save or (self.manager is not None and self.manager.winfo_exists()): continue
                    if self.suppress_vk is not None and event[1][1]==self.suppress_vk: continue
                    editing=self.focused_hotkey() if self.page=='recorder' else None
                    if editing is not None and not self.worker:
                        self.assign_hotkey(editing,event[2]); continue
                    for name,action in matching_actions(self.bound,event[1]).items():
                        if action==2 or name in self.sessions: self.stop_session(name)
                        else: self.start_session(name)
                elif kind=='session':
                    name,ev=event[1:]; state=self.session_state.setdefault(name,{})
                    if ev[0]=='recording':
                        worker=self.sessions.get(name)
                        if worker and not worker.stop_requested.is_set(): state.update(status='Recording',started=ev[1],detail='Saving to: '+ev[2])
                    elif ev[0]=='warning': state['warning']=ev[1]
                    elif ev[0]=='done':
                        self.sessions.pop(name,None); state.clear(); state.update(status='Saved' if ev[1] else 'Recording failed' if ev[2] else 'Ready',detail=ev[1] or ev[2] or 'Recording canceled.',warning=ev[2] or '')
                        if ev[2]: self.home_info.set(name+': '+ev[2])
                        if self.closing and not self.sessions: self.finish_close(); return
                    self.paint_profile(name)
                    if name==self.profile_name: self.update_session_ui()
                    if ev[0]=='done': self.refresh_gallery()
        except queue.Empty: pass
        if self.suppress_vk is not None and not (U.GetAsyncKeyState(self.suppress_vk)&0x8000): self.suppress_vk=None
        if self.page=='recorder':
            if self.started is not None:
                seconds=int(time.monotonic()-self.started); text=f'● RECORDING  {seconds//3600:02d}:{seconds//60%60:02d}:{seconds%60:02d}'
                if self.status.get()!=text: self.status.set(text)
                self._status_color('#ff7777')
            else: self._status_color('#78dba8')
        self.root.after(50,self.poll)
    def close(self):
        dialog=self.gallery.merge_dialog
        if dialog is not None and dialog.preview_task is not None:
            dialog.lift(); return
        if self.gallery.busy:
            messagebox.showinfo('Video export','A video is being saved. Close the app after the export finishes.',parent=self.root); return
        if self.page=='recorder' and not self.persist_open_profile(): return
        if self.sessions:
            self.closing=True
            for name in list(self.sessions): self.stop_session(name)
        else: self.finish_close()
    def finish_close(self):
        if hasattr(self,'window_scale'):
            if self.root.state()=='normal': self.window_scale.normal_size=(self.root.winfo_width(),self.root.winfo_height())
            self.window_scale.persist()
        self.save(); self.hotkeys.commands.put(('quit',None)); self.hotkeys.join(timeout=1); self.root.destroy()

if __name__=='__main__':
    # The mutex lives for the entire process lifetime (including final saves).
    mutex=K.CreateMutexW(None,False,'Local\\AppRecorder.SingleInstance')
    mutex_error=C.get_last_error()
    if not mutex:
        U.MessageBoxW(None,'Could not initialize App Recorder. Windows error '+str(mutex_error),'App Recorder',0x10)
        sys.exit(1)
    if mutex_error==183:
        K.CloseHandle(mutex)
        U.MessageBoxW(None,'App Recorder is already open. Use the existing window.','App Recorder',0x40)
        sys.exit(0)
    try:
        # Set an explicit app identity before creating any Tk windows.
        try:
            set_app_id = C.windll.shell32.SetCurrentProcessExplicitAppUserModelID
            set_app_id.argtypes = [W.LPCWSTR]
            set_app_id.restype = C.c_long
            set_app_id('AppRecorder.Desktop.Recorder')
        except (AttributeError, OSError):
            logging.exception('Unable to set Windows taskbar identity')
        root=tk.Tk()
        try:
            # Source and PyInstaller builds both keep the icon next to the module.
            icon_path = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'START.ico'
            root.iconbitmap(default=str(icon_path))
            root.iconbitmap(str(icon_path))
        except (OSError, tk.TclError):
            logging.exception('Unable to apply App Recorder icon')
        App(root)
        if '--minimize-launcher' in sys.argv:
            root.after(250,minimize_launcher)
        root.mainloop()
    except Exception:
        if '--minimize-launcher' in sys.argv: restore_launcher()
        traceback.print_exc()
        sys.exit(1)
    finally:
        K.CloseHandle(mutex)
