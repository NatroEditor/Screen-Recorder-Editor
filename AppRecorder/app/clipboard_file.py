"""Place a local video file on the Windows file clipboard (CF_HDROP)."""
from pathlib import Path
import ctypes as C
from ctypes import wintypes as W
import struct
import time


def drop_payload(path):
    # DROPFILES: offset, POINT, fNC, fWide; followed by double-NUL UTF-16 filenames.
    return struct.pack('<IiiII',20,0,0,0,1)+(str(path)+'\0\0').encode('utf-16-le')


def copy_video_to_clipboard(path, hwnd):
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower()!='.mp4':
        raise ValueError('Select an existing MP4 recording.')
    u=C.WinDLL('user32',use_last_error=True)
    k=C.WinDLL('kernel32',use_last_error=True)
    u.OpenClipboard.argtypes=[W.HWND]; u.OpenClipboard.restype=W.BOOL
    u.EmptyClipboard.argtypes=[]; u.EmptyClipboard.restype=W.BOOL
    u.CloseClipboard.argtypes=[]; u.CloseClipboard.restype=W.BOOL
    u.SetClipboardData.argtypes=[W.UINT,W.HANDLE]; u.SetClipboardData.restype=W.HANDLE
    u.RegisterClipboardFormatW.argtypes=[W.LPCWSTR]; u.RegisterClipboardFormatW.restype=W.UINT
    k.GlobalAlloc.argtypes=[W.UINT,C.c_size_t]; k.GlobalAlloc.restype=W.HGLOBAL
    k.GlobalLock.argtypes=[W.HGLOBAL]; k.GlobalLock.restype=C.c_void_p
    k.GlobalUnlock.argtypes=[W.HGLOBAL]; k.GlobalUnlock.restype=W.BOOL
    k.GlobalFree.argtypes=[W.HGLOBAL]; k.GlobalFree.restype=W.HGLOBAL
    def allocate(data):
        h=k.GlobalAlloc(0x42,len(data))
        if not h: raise C.WinError(C.get_last_error())
        ptr=k.GlobalLock(h)
        if not ptr:
            k.GlobalFree(h); raise C.WinError(C.get_last_error())
        try: C.memmove(ptr,data,len(data))
        finally: k.GlobalUnlock(h)
        return h
    h=allocate(drop_payload(path)); opened=False
    try:
        for _ in range(8):
            if u.OpenClipboard(hwnd): opened=True; break
            time.sleep(.025)
        if not opened: raise RuntimeError('Clipboard is busy. Try Copy again.')
        if not u.EmptyClipboard(): raise C.WinError(C.get_last_error())
        if not u.SetClipboardData(15,h): raise C.WinError(C.get_last_error())
        h=None # Ownership transferred to Windows.
        # Advertise copying, rather than moving, when Explorer pastes the file.
        fmt=u.RegisterClipboardFormatW('Preferred DropEffect')
        if fmt:
            try: effect=allocate(struct.pack('<I',1))
            except OSError: effect=None
            if effect and not u.SetClipboardData(fmt,effect): k.GlobalFree(effect)
    finally:
        if opened: u.CloseClipboard()
        if h: k.GlobalFree(h)
