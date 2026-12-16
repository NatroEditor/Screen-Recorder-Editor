"""Main-window size persistence and proportional scaling (not recording resolution)."""
import json
import time
import sys
import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
from tkinter import ttk, font as tkfont
from pathlib import Path

BASE_W, BASE_H = 1050, 760
LIVE_INTERVAL_MS = 33
SAVE_DELAY_MS = 400

def fit_size(size, work):
    mw,mh=max(1,work[0]-48),max(1,work[1]-48)
    try: w,h=(int(x) for x in size)
    except (TypeError,ValueError,OverflowError): w,h=BASE_W,BASE_H
    return max(min(960,mw),min(w,mw)),max(min(630,mh),min(h,mh))

def read_size(path,work):
    try: size=json.loads(Path(path).read_text(encoding='utf8'))['size']
    except (OSError,ValueError,KeyError,TypeError): size=(BASE_W,BASE_H)
    return fit_size(size,work)

def factor(w,h):
    return round(max(.8,min(2.0,w/BASE_W,h/BASE_H)),2)

def native_move_resize_check():
    """Check only this UI thread's Windows move/size modal-loop flag."""
    if sys.platform != 'win32': return lambda: False
    try:
        class GUIINFO(C.Structure):
            _fields_ = [('cbSize', W.DWORD), ('flags', W.DWORD)] + [(name, W.HWND) for name in ('active','focus','capture','menu','movesize','caret')] + [('rect', W.RECT)]
        user=C.WinDLL('user32',use_last_error=True)
        kernel=C.WinDLL('kernel32',use_last_error=True)
        kernel.GetCurrentThreadId.restype=W.DWORD
        tid=kernel.GetCurrentThreadId()
        get=user.GetGUIThreadInfo
        get.argtypes=[W.DWORD,C.POINTER(GUIINFO)]; get.restype=W.BOOL
        def moving():
            info=GUIINFO(); info.cbSize=C.sizeof(info)
            return bool(get(tid,C.byref(info)) and info.flags & 2)
        return moving
    except (OSError,AttributeError): return lambda: False

class WindowScale:
    def __init__(self, app, path):
        self.app=app; self.root=app.root; self.path=Path(path); self.job=None; self.last=None; self.normal_size=None; self.written_size=None
        self.observed_size=None; self.applied_size=None; self.last_motion=0.0; self.native_busy=native_move_resize_check()
        self.save_job=None; self.style=ttk.Style(self.root); self.style_values={}; self.last_padding=None
        self.fonts={}; self.font_sizes={}; self.widget_specs={}; self.widget_page=None
        # Assign shared named fonts once. Updating the font size thereafter
        # avoids rebuilding entire ttk style definitions on every resize.
        for name,size,bold in [('.',10,False),('Title.TLabel',23,True),('Status.TLabel',15,True),('Record.TButton',12,True),('Profile.TButton',10,False)]:
            self.style.configure(name,font=self.shared_font(('Segoe UI',size,'bold' if bold else 'normal')))
        self.root.bind('<Configure>',self.changed,add='+')
        self.job=self.root.after_idle(self.apply)
    def shared_font(self,spec):
        spec=tuple(spec)
        if spec not in self.fonts:
            self.fonts[spec]=tkfont.Font(root=self.root,font=spec)
            self.font_sizes[spec]=int(spec[1])
        return self.fonts[spec]

    def interacting(self):
        return time.monotonic()-self.last_motion < .25 or self.native_busy()
    def changed(self,event):
        if event.widget!=self.root: return
        self.last_motion=time.monotonic()
        size=(event.width,event.height)
        # Moving the title bar is not a resize. Never write settings or
        # rebuild thumbnails merely because the window's coordinates change.
        if size==self.observed_size: return
        self.observed_size=size
        # Throttle instead of debounce: an uninterrupted drag still gets
        # live scale updates, with at most one queued layout pass.
        if self.job is None: self.job=self.root.after(LIVE_INTERVAL_MS,self.apply)
        if self.save_job is not None: self.root.after_cancel(self.save_job)
        self.save_job=self.root.after(SAVE_DELAY_MS,self.save_when_settled)
    def save_when_settled(self):
        self.save_job=None
        if self.interacting():
            self.save_job=self.root.after(150,self.save_when_settled); return
        self.persist()
    def style_option(self,name,option,value):
        key=(name,option)
        if self.style_values.get(key)!=value:
            self.style.configure(name,**{option:value}); self.style_values[key]=value
    def apply(self):
        self.job=None
        if self.root.state() in ('iconic','withdrawn'): return
        w,h=self.root.winfo_width(),self.root.winfo_height()
        if min(w,h)<100: return
        size=(w,h); self.observed_size=size
        if self.root.state()=='normal' and size!=self.normal_size:
            self.normal_size=size
            if self.save_job is None: self.save_job=self.root.after(SAVE_DELAY_MS,self.save_when_settled)
        if size==self.applied_size: return
        self.applied_size=size
        s=factor(w,h)
        if s==self.last: return
        self.last=s
        px=lambda n:max(1,round(n*s))
        self.update_fonts(s)
        for name,pad in [('TButton',8),('TEntry',5),('TCombobox',5),('Record.TButton',10)]: self.style_option(name,'padding',px(pad))
        self.style_option('Profile.TButton','padding',(px(8),px(10)))
        padding=px(22)
        if padding!=self.last_padding:
            self.app.host.configure(padding=padding); self.last_padding=padding
        # Only visible page's explicit wrap lengths need recalculation.
        # The hidden page is updated when shown; thumbnails scale separately.
        self.app.gallery.set_scale(s)
        self.scale_widgets(s)
    def update_fonts(self,s):
        for spec,font in self.fonts.items():
            n=int(spec[1]); size=(1 if n>0 else -1)*max(1,round(abs(n)*s))
            if self.font_sizes.get(spec)!=size:
                font.configure(size=size); self.font_sizes[spec]=size

    def visible_page(self):
        return self.app.home if self.app.page=='menu' else self.app.shell

    def refresh_widgets(self):
        # Called on page changes, not each resize. Don't walk all the video
        # cards: Gallery manages their wrap lengths as part of its own pass.
        self.widget_specs={}
        self.widget_page=self.visible_page()
        def visit(w):
            for child in w.winfo_children():
                if isinstance(child,tk.Toplevel): continue
                if child is self.app.gallery.items: continue
                if isinstance(child,(tk.Button,tk.Label,ttk.Label)):
                    try:
                        if not hasattr(child,'_scale_font'):
                            spec=child.cget('font')
                            if spec:
                                parts=child.tk.splitlist(spec)
                                if len(parts)>=2 and str(parts[1]).lstrip('-').isdigit(): child._scale_font=tuple(parts)
                        if hasattr(child,'_scale_font'):
                            font=self.shared_font(child._scale_font)
                            if str(child.cget('font'))!=str(font): child.configure(font=font)
                    except (tk.TclError,ValueError): pass
                if isinstance(child,ttk.Label):
                    try:
                        if not hasattr(child,'_scale_wrap'): child._scale_wrap=int(child.cget('wraplength'))
                        if child._scale_wrap>0: self.widget_specs[child]=child._scale_wrap
                    except (tk.TclError,ValueError): pass
                visit(child)
        visit(self.widget_page)
        self.update_fonts(self.last or 1)
        self.scale_widgets(self.last or 1)

    def scale_widgets(self,s):
        if self.widget_page is not self.visible_page():
            self.refresh_widgets(); return
        for child,base in list(self.widget_specs.items()):
            length=max(1,round(base*s))
            if getattr(child,'_applied_wrap',None)==length: continue
            try:
                child.configure(wraplength=length); child._applied_wrap=length
            except tk.TclError: self.widget_specs.pop(child,None)
    def persist(self):
        if not self.normal_size or self.normal_size==self.written_size: return
        try:
            data=json.dumps({'size':self.normal_size}); tmp=self.path.with_suffix('.tmp'); tmp.write_text(data,encoding='utf8'); tmp.replace(self.path); self.written_size=self.normal_size
        except OSError: pass
