"""Three persistent, named geometry slots per editor. No media is modified."""
import json
import math
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

SLOTS = 3
FILE = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'AppRecorder' / 'spatial-presets.json'

def read_presets(path=None):
    path = FILE if path is None else Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        data = {}
    if not isinstance(data, dict): data = {}
    result = {}
    for role in ('crop', 'overlay'):
        slots = data.get(role, [])
        if not isinstance(slots, list): slots = []
        clean = []
        for item in slots[:SLOTS]:
            try:
                name = item['name'].strip()
                rect = list(map(float, item['rect']))
                if not name or len(name) > 40 or len(rect) != 4 or not all(math.isfinite(v) for v in rect): raise ValueError()
                x,y,w,h = rect
                if min(x,y) < 0 or min(w,h) <= 0 or x+w > 1.000001 or y+h > 1.000001: raise ValueError()
                clean.append({'name':name,'rect':rect})
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                clean.append(None)
        result[role] = clean + [None]*(SLOTS-len(clean))
    return result

def write_slot(role, index, value, path=None):
    if role not in ('crop','overlay') or not 0 <= index < SLOTS: raise ValueError('Invalid preset slot.')
    path = FILE if path is None else Path(path)
    data = read_presets(path)
    data[role][index] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(data, f, indent=2)
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def normalized(rect, width, height):
    width, height = width//2*2, height//2*2
    x,y,w,h = rect
    if width < 2 or height < 2 or min(x,y)<0 or min(w,h)<2 or x+w>width or y+h>height or any(v%2 for v in rect):
        raise ValueError('Choose a valid size and position first.')
    return [x/width, y/height, w/width, h/height]

def to_pixels(rect, width, height):
    width, height = width//2*2, height//2*2
    if width < 2 or height < 2: raise ValueError('Choose media first.')
    x,y,w,h = rect
    even = lambda value: int(round(value/2))*2
    w = min(width, max(2, even(w*width)))
    h = min(height, max(2, even(h*height)))
    x = min(width-w, max(0, even(x*width)))
    y = min(height-h, max(0, even(y*height)))
    return x,y,w,h

class SpatialPresets(ttk.Frame):
    def __init__(self, parent, editor, role, apply_rect):
        super().__init__(parent)
        self.editor, self.role, self.apply_rect = editor, role, apply_rect
        self.buttons = []
        self.menu = None
        ttk.Label(self, text='Custom presets (3)', font=('Segoe UI',10,'bold')).grid(row=0,column=0,columnspan=3,sticky='w')
        for i in range(SLOTS):
            self.columnconfigure(i, weight=1, uniform='custompresets')
            b=ttk.Button(self, text=f'+ Preset {i+1}', command=lambda n=i:self.click(n))
            b.grid(row=1,column=i,sticky='ew',padx=(0,4) if i<2 else 0,pady=(3,0))
            b.bind('<Button-3>',lambda e,n=i:self.context(e,n))
            self.buttons.append(b)
        ttk.Label(self,text='Click to apply or create. Right-click to edit or delete.',style='OverlayCompact.TLabel' if role=='overlay' else 'TLabel').grid(row=2,column=0,columnspan=3,sticky='w',pady=(2,0))
        self.refresh()

    def ready(self):
        return self.editor.rect is not None and self.editor.w>=2 and self.editor.h>=2 and min(self.editor.rect[2:])>=2

    def refresh(self):
        try: self.slots=read_presets()[self.role]
        except OSError as exc:
            self.slots=[None]*SLOTS
            print('Preset read:', exc)
        for i,b in enumerate(self.buttons):
            p=self.slots[i]
            b.configure(text=p['name'] if p else f'+ Preset {i+1}',state='normal' if self.ready() else 'disabled')

    def store(self, i, value):
        try: write_slot(self.role,i,value)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Preset',str(exc),parent=self.editor); return False
        self.refresh();return True

    def name(self, initial):
        value=simpledialog.askstring('Preset name','Enter a name (up to 40 characters):',initialvalue=initial,parent=self.editor)
        if value is None:return None
        value=value.strip()
        if not value or len(value)>40:
            messagebox.showerror('Preset name','Enter a name from 1 to 40 characters.',parent=self.editor);return None
        return value

    def capture(self):
        if not self.ready():raise ValueError('Choose media and a valid rectangle first.')
        return normalized(self.editor.rect,self.editor.w,self.editor.h)

    def click(self,i):
        self.refresh()
        if not self.ready():return
        p=self.slots[i]
        if p is not None:
            self.apply_rect(to_pixels(p['rect'],self.editor.w,self.editor.h));return
        name=self.name(f'Preset {i+1}')
        if name is not None:
            try:self.store(i,{'name':name,'rect':self.capture()})
            except ValueError as exc:messagebox.showerror('Preset',str(exc),parent=self.editor)

    def context(self,e,i):
        self.refresh();p=self.slots[i]
        if not p:return 'break'
        menu=tk.Menu(self,tearoff=False)
        self.menu=menu
        menu.add_command(label='Rename',command=lambda:self.rename(i))
        menu.add_command(label='Modify size / location',state='normal' if self.ready() else 'disabled',command=lambda:self.edit_geometry(i))
        menu.add_command(label='Save current size / location',state='normal' if self.ready() else 'disabled',command=lambda:self.update_current(i))
        menu.add_separator()
        menu.add_command(label='Delete Preset',foreground='#c62828',command=lambda:self.delete(i))
        try:menu.tk_popup(e.x_root,e.y_root)
        finally:menu.grab_release()
        return 'break'

    def rename(self,i):
        self.refresh();p=self.slots[i]
        if p:
            name=self.name(p['name'])
            if name is not None:self.store(i,{**p,'name':name})

    def update_current(self,i):
        self.refresh();p=self.slots[i]
        if p:
            try:self.store(i,{**p,'rect':self.capture()})
            except ValueError as exc:messagebox.showerror('Preset',str(exc),parent=self.editor)

    def delete(self,i):
        self.refresh();p=self.slots[i]
        if p and messagebox.askyesno('Delete preset',f'Delete "{p["name"]}"? No videos will be deleted.',parent=self.editor):self.store(i,None)

    def edit_geometry(self,i):
        self.refresh();p=self.slots[i]
        if not p or not self.ready():return
        width,height=self.editor.w//2*2,self.editor.h//2*2
        win=tk.Toplevel(self.editor);win.title('Modify preset — '+p['name']);win.transient(self.editor);win.resizable(False,False)
        body=ttk.Frame(win,padding=16);body.pack(fill='both',expand=True)
        ttk.Label(body,text='Size and location',font=('Segoe UI',14,'bold')).grid(row=0,column=0,columnspan=2,sticky='w')
        ttk.Label(body,text=f'Current frame: {width} × {height} pixels').grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,10))
        values=[];entries=[]
        for row,(label,value) in enumerate(zip(('X position','Y position','Width','Height'),to_pixels(p['rect'],width,height)),2):
            ttk.Label(body,text=label).grid(row=row,column=0,sticky='w',pady=4,padx=(0,16))
            var=tk.StringVar(master=win,value=str(value));values.append(var)
            entry=ttk.Entry(body,textvariable=var,width=12);entry.grid(row=row,column=1,pady=4);entries.append(entry)
        ttk.Label(body,text='Use even pixel values to keep MP4 dimensions valid.').grid(row=6,column=0,columnspan=2,sticky='w',pady=(6,8))
        def save():
            try: rect=tuple(int(v.get()) for v in values); norm=normalized(rect,width,height)
            except ValueError as exc:
                messagebox.showerror('Preset size / location',str(exc),parent=win);return
            if self.store(i,{**p,'rect':norm}):win.destroy();self.apply_rect(rect)
        ttk.Button(body,text='Cancel',command=win.destroy).grid(row=7,column=0,sticky='w')
        ttk.Button(body,text='Save preset',command=save).grid(row=7,column=1,sticky='e')
        win.bind('<Escape>',lambda e:win.destroy());win.bind('<Return>',lambda e:save())
        win.grab_set();entries[0].focus_set()
