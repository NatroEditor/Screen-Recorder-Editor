"""Visual, non-destructive crop and picture-in-picture controls."""
from pathlib import Path
import tkinter as tk
import queue
import threading
import time
import math
import re
from tkinter import ttk, filedialog, messagebox
import cv2
from audio_tools import AudioPlayback
from overlay_timeline import OverlayTimeline, clamp_start
from spatial_presets import SpatialPresets
from aspect_lock import draw_locked, resize_locked
from video_tools import BG, read_frame, image_data, media_info, video_info, overlay_geometry, overlay_timing, STILL_EXTENSIONS, is_still, aspect_canvas, fit_video_dialog, fit_dimensions, place_media_window


def adjust_crop(rect, mode, dx, dy, width, height):
    """Move or resize on the even-pixel grid without crossing frame edges."""
    x,y,w,h=rect
    right,bottom=x+w,y+h
    dx,dy=round(dx/2)*2,round(dy/2)*2
    width,height=width//2*2,height//2*2
    if mode=='move':
        x=max(0,min(width-w,x+dx)); y=max(0,min(height-h,y+dy))
        return x,y,w,h
    if 'w' in mode: x=max(0,min(right-2,x+dx))
    if 'e' in mode: right=max(x+2,min(width,right+dx))
    if 'n' in mode: y=max(0,min(bottom-2,y+dy))
    if 's' in mode: bottom=max(y+2,min(height,bottom+dy))
    return x,y,right-x,bottom-y


class AspectRatioButton(tk.Button):
    """Prominent toggle for the selection's aspect ratio, not the window."""
    def __init__(self, parent, variable, on_change):
        self.variable=variable
        self.on_change=on_change
        super().__init__(parent, font=('Segoe UI',12,'bold'), padx=12, pady=7,
                         relief='flat', bd=0, fg='white', activeforeground='white',
                         disabledforeground='#cbd5e1', cursor='hand2',
                         highlightthickness=1, highlightbackground='#64748b',
                         highlightcolor='#93c5fd', command=self.toggle)
        self.paint()

    def paint(self):
        on=self.variable.get()
        disabled=str(self.cget('state'))=='disabled'
        color='#475569' if disabled else '#16803c' if on else '#334155'
        self.configure(text='Lock Aspect Ratio: '+('On' if on else 'Off'),
                       bg=color, activebackground=color,
                       cursor='arrow' if disabled else 'hand2')

    def toggle(self):
        if str(self.cget('state'))=='disabled': return
        self.variable.set(not self.variable.get())
        self.paint()
        self.on_change()

    def configure(self, cnf=None, **kw):
        result=super().configure(cnf, **kw)
        if 'state' in kw or isinstance(cnf,dict) and 'state' in cnf:
            self.paint()
        return result

    config=configure


class CropDialog(tk.Toplevel):
    def __init__(self,parent,path,save):
        self.frame=read_frame(path)
        _,_,self.w,self.h=video_info(path)
        self.w=min(self.w,self.frame.shape[1]); self.h=min(self.h,self.frame.shape[0])
        self.rect=(0,0,self.w//2*2,self.h//2*2)
        self.drag=None; self.mapping=None; self.photo=None
        self.selected=False; self.key_mode='move'
        super().__init__(parent)
        self.title('Crop video — '+Path(path).name); self.withdraw()
        self.configure(bg=BG); self.transient(parent.winfo_toplevel())
        body=ttk.Frame(self,padding=14); body.pack(fill='both',expand=True)
        title=ttk.Label(body,text='Crop video',font=('Segoe UI',15,'bold')); title.pack(anchor='w')
        intro=ttk.Label(body,text='Draw a crop, drag inside to move, or drag an edge/corner to resize.'); intro.pack(anchor='w',pady=(4,8))
        footer=ttk.Frame(body); footer.pack(side='bottom',fill='x')
        self.canvas=aspect_canvas(body,self.w,self.h)
        self.canvas.bind('<Configure>',lambda e:self.render())
        self.canvas.bind('<ButtonPress-1>',self.start_drag); self.canvas.bind('<B1-Motion>',self.move_drag); self.canvas.bind('<ButtonRelease-1>',self.end_drag)
        self.canvas.bind('<Motion>',self.hover)
        for key,dx,dy in [('Left',-2,0),('Right',2,0),('Up',0,-2),('Down',0,2)]:
            self.canvas.bind('<'+key+'>',lambda e,a=dx,b=dy:self.arrow(a,b))
        self.info=ttk.Label(footer,text=f'Output: {self.rect[2]} × {self.rect[3]} pixels  |  Original: {self.w} × {self.h}'); self.info.pack(anchor='w',pady=(6,2))
        self.hint=ttk.Label(footer,text='Arrow keys: click inside to move, or click a handle to resize. No modifier needed.'); self.hint.pack(anchor='w',pady=(0,6))
        locks=ttk.Frame(footer); locks.pack(fill='x',pady=(0,5))
        self.aspect_ratio=tk.BooleanVar(master=self,value=False); self.locked_ratio=self.rect[2]/self.rect[3]
        self.aspect_button=AspectRatioButton(locks,self.aspect_ratio,self.lock_rectangle)
        self.aspect_button.pack(anchor='w',side='left')
        self.custom_presets=SpatialPresets(footer,self,'crop',self.apply_custom_preset); self.custom_presets.pack(fill='x',pady=(0,8))
        controls=ttk.Frame(footer); controls.pack(fill='x')
        ttk.Button(controls,text='Reset crop',command=self.reset).pack(side='left')
        ttk.Button(controls,text='Cancel',command=self.destroy).pack(side='left',padx=8)
        self.save_button=ttk.Button(controls,text='Save cropped copy',command=lambda:self.finish(save)); self.save_button.pack(side='right')
        fit_video_dialog(self,parent,body,footer,(title,intro),(self.info,self.hint),(self.w,self.h),padding=28,minimum_width=480)
        self.render()

    def render(self):
        cw,ch=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(cw,ch)<2:return
        scale=min(cw/self.w,ch/self.h)
        dw,dh=max(1,int(self.w*scale)),max(1,int(self.h*scale))
        resized=cv2.resize(self.frame,(dw,dh))
        self.photo=tk.PhotoImage(data=image_data(resized,dw,dh),format='PPM',master=self)
        ox,oy=(cw-dw)/2,(ch-dh)/2
        self.mapping=ox,oy,dw/self.w,dh/self.h
        self.canvas.delete('all'); self.canvas.create_image(ox,oy,image=self.photo,anchor='nw')
        self.draw_rect()

    def draw_rect(self):
        if self.mapping is None:return
        ox,oy,sx,sy=self.mapping; x,y,w,h=self.rect
        self.canvas.delete('crop'); self.canvas.create_rectangle(ox+x*sx,oy+y*sy,ox+(x+w)*sx,oy+(y+h)*sy,outline='#70e5a5',width=2,tags='crop')
        if self.selected and min(w,h)>=2:
            for mode,hx,hy in self.handles():
                fill='#ffffff' if mode==self.key_mode else '#70e5a5'
                self.canvas.create_rectangle(hx-4,hy-4,hx+4,hy+4,fill=fill,outline='#163d2c',tags='crop')
        self.info.configure(text=f'Output: {w} × {h} pixels  |  Original: {self.w} × {self.h}')
        self.save_button.configure(state='normal' if min(w,h)>=2 else 'disabled')

    def point(self,e):
        ox,oy,sx,sy=self.mapping
        return min(self.w,max(0,int((e.x-ox)/sx))),min(self.h,max(0,int((e.y-oy)/sy)))

    def handles(self):
        ox,oy,sx,sy=self.mapping; x,y,w,h=self.rect
        l,t,r,b=ox+x*sx,oy+y*sy,ox+(x+w)*sx,oy+(y+h)*sy
        mx,my=(l+r)/2,(t+b)/2
        return [('nw',l,t),('ne',r,t),('sw',l,b),('se',r,b),('n',mx,t),('s',mx,b),('w',l,my),('e',r,my)]

    def hit(self,e):
        if not self.selected or self.mapping is None:return 'draw'
        handles=self.handles()
        close=[(abs(e.x-hx)+abs(e.y-hy),mode) for mode,hx,hy in handles if abs(e.x-hx)<=8 and abs(e.y-hy)<=8]
        if close:return min(close)[1]
        ox,oy,sx,sy=self.mapping; x,y,w,h=self.rect
        l,t,r,b=ox+x*sx,oy+y*sy,ox+(x+w)*sx,oy+(y+h)*sy
        if l-5<=e.x<=r+5 and t-5<=e.y<=b+5:
            side=('n' if abs(e.y-t)<=5 else 's' if abs(e.y-b)<=5 else '')+('w' if abs(e.x-l)<=5 else 'e' if abs(e.x-r)<=5 else '')
            return side or 'move'
        return 'draw'

    def hover(self,e):
        if self.drag is not None:return
        mode=self.hit(e)
        cursor={'move':'fleur','n':'sb_v_double_arrow','s':'sb_v_double_arrow','w':'sb_h_double_arrow','e':'sb_h_double_arrow'}.get(mode,'crosshair' if mode=='draw' else 'sizing')
        try:self.canvas.configure(cursor=cursor)
        except tk.TclError:self.canvas.configure(cursor='crosshair')

    def start_drag(self,e):
        if self.mapping is None:return
        self.canvas.focus_set()
        mode=self.hit(e)
        self.drag=(mode,self.point(e),self.rect)
        self.key_mode='move' if mode=='draw' else mode
        self.draw_rect()

    def lock_rectangle(self):
        if self.rect is not None and min(self.rect[2:])>=2:
            self.locked_ratio=self.rect[2]/self.rect[3]
        self.canvas.focus_set()

    def adjust_rectangle(self,rect,mode,dx,dy):
        if self.aspect_ratio.get():
            return resize_locked(rect,mode,dx,dy,self.w,self.h,self.locked_ratio)
        return adjust_crop(rect,mode,dx,dy,self.w,self.h)

    def move_drag(self,e):
        if self.drag is None:return
        mode,(x,y),original=self.drag; xx,yy=self.point(e)
        if mode=='draw' and self.aspect_ratio.get():
            self.rect=draw_locked((x,y),(xx,yy),self.locked_ratio,self.w,self.h)
            self.selected=min(self.rect[2:])>=2
        elif mode=='draw':
            a,b=sorted((x,xx)); c,d=sorted((y,yy))
            a,b,c,d=(v//2*2 for v in (a,b,c,d))
            self.rect=(a,c,b-a,d-c)
            self.selected=min(self.rect[2:])>=2
        else:
            self.rect=self.adjust_rectangle(original,mode,xx-x,yy-y)
        self.draw_rect()

    def end_drag(self,e):
        if self.drag is None:return
        mode,start,original=self.drag
        if mode=='draw' and self.point(e)==start:
            self.rect=original
            self.draw_rect()
        else:
            self.move_drag(e)
            if min(self.rect[2:])<2:
                self.rect=original; self.selected=False; self.draw_rect()
        self.drag=None; self.hover(e)

    def arrow(self,dx,dy):
        if self.drag is None and self.selected:
            self.rect=self.adjust_rectangle(self.rect,self.key_mode,dx,dy)
            self.draw_rect()
        return 'break'

    def apply_custom_preset(self,rect):
        self.rect=rect; self.locked_ratio=rect[2]/rect[3]; self.selected=True; self.drag=None; self.key_mode='move'
        self.canvas.focus_set(); self.draw_rect()

    def reset(self):
        self.rect=(0,0,self.w//2*2,self.h//2*2); self.locked_ratio=self.rect[2]/self.rect[3]; self.drag=None; self.selected=False; self.key_mode='move'; self.draw_rect()

    def finish(self,save):
        if min(self.rect[2:])<2:return
        rect=self.rect; self.destroy(); save(rect)


VIDEO_EXTENSIONS={'.mp4','.mov','.avi','.mkv','.webm'}


def preferred_overlay_role(path):
    """Recognize App Recorder crop exports, including edited copies of them.

    Overlay exports use the background geometry, so they reset this hint.
    Names of ordinary recordings do not carry crop metadata.
    """
    if is_still(path): return 'bg'
    geometry_edits=re.findall(r'_(cropped|overlay)(?=_|$)',Path(path).stem.lower())
    return 'fg' if geometry_edits and geometry_edits[-1]=='cropped' else 'bg'


def overlay_choices(folder, role):
    """List complete local media, newest first, without opening a file explorer."""
    extensions=VIDEO_EXTENSIONS | STILL_EXTENSIONS if role=='bg' else VIDEO_EXTENSIONS
    rows=[]
    try:
        for p in Path(folder).iterdir():
            try:
                if p.is_file() and p.suffix.lower() in extensions and not p.name.lower().endswith('.part.mp4') and not p.name.startswith('.apprecorder-'):
                    rows.append((p.stat().st_mtime,p))
            except OSError: pass
    except OSError: pass
    return [p for _,p in sorted(rows,key=lambda row:(preferred_overlay_role(row[1])==role,row[0],row[1].name),reverse=True)]


class OverlayMediaPicker(tk.Toplevel):
    """Choose one saved video or background image using a scrollable gallery."""
    def __init__(self,parent,folder,role,current,chosen):
        super().__init__(parent)
        self.role=role; self.folder=Path(folder); self.chosen=chosen
        self.paths=overlay_choices(folder,role)
        self.current=Path(current) if current is not None else None
        self.selection=tk.StringVar(master=self,value=str(self.current) if self.current in self.paths else '')
        self.photos={}; self.rows={}; self.results=queue.Queue(); self.cancel=threading.Event(); self.job=None
        self.title('Choose background' if role=='bg' else 'Choose video on top')
        self.geometry('760x560'); self.minsize(460,350); self.configure(bg=BG); self.transient(parent)
        body=ttk.Frame(self,padding=14); body.pack(fill='both',expand=True)
        ttk.Label(body,text=self.title(),font=('Segoe UI',15,'bold')).pack(anchor='w')
        ttk.Label(body,text='Normal clips and pictures are listed first.' if role=='bg' else 'Cropped clips are listed first. Other videos are still available.',wraplength=650).pack(anchor='w',pady=(4,10))
        area=ttk.Frame(body); area.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(area,bg=BG,highlightthickness=0); self.canvas.pack(side='left',fill='both',expand=True)
        bar=ttk.Scrollbar(area,orient='vertical',command=self.canvas.yview); bar.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=bar.set)
        items=ttk.Frame(self.canvas); wid=self.canvas.create_window((0,0),window=items,anchor='nw')
        items.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(wid,width=e.width))
        self.bind('<MouseWheel>',lambda e:self.scroll(-int(e.delta/120)))
        self.bind('<Button-4>',lambda e:self.scroll(-1)); self.bind('<Button-5>',lambda e:self.scroll(1))
        if not self.paths: ttk.Label(items,text='No matching files in your save folder. Use Browse for another file.').pack(anchor='w',pady=12)
        for p in self.paths:
            row=ttk.Frame(items,padding=(3,7)); row.pack(fill='x'); row.columnconfigure(2,weight=1)
            ttk.Radiobutton(row,variable=self.selection,value=str(p),command=self.update_selection).grid(row=0,column=0,rowspan=2,padx=(0,8))
            holder=tk.Frame(row,width=144,height=81,bg='#263244'); holder.grid(row=0,column=1,rowspan=2,padx=(0,12)); holder.pack_propagate(False)
            pic=tk.Label(holder,text='Loading…',bg='#263244',fg='white'); pic.pack(fill='both',expand=True)
            name=ttk.Label(row,text=p.name,wraplength=420); name.grid(row=0,column=2,sticky='sw')
            meta=ttk.Label(row,text='Picture' if is_still(p) else 'Video'); meta.grid(row=1,column=2,sticky='nw',pady=(5,0))
            self.rows[p]=(pic,meta)
            for widget in (row,holder,pic,name,meta):
                widget.bind('<Button-1>',lambda e,p=p:self.select(p))
                widget.bind('<Double-Button-1>',lambda e,p=p:self.accept(p))
            ttk.Separator(items).pack(fill='x')
        controls=ttk.Frame(body); controls.pack(fill='x',pady=(10,0))
        ttk.Button(controls,text='Cancel',command=self.destroy).pack(side='left')
        ttk.Button(controls,text='Browse…',command=self.browse).pack(side='left',padx=8)
        self.ok=ttk.Button(controls,text='Use selected',command=lambda:self.accept(Path(self.selection.get()))); self.ok.pack(side='right')
        self.update_selection(); self.protocol('WM_DELETE_WINDOW',self.destroy)
        self.bind('<Escape>',lambda e:self.destroy()); self.bind('<Destroy>',self.cleanup,add='+')
        self.grab_set()
        def worker():
            for p in self.paths:
                if self.cancel.is_set():break
                try:
                    frame=read_frame(p); data=image_data(frame,144,81)
                    if is_still(p): desc=f'Picture  |  {frame.shape[1]} × {frame.shape[0]}'
                    else:
                        fps,count,w,h=video_info(p); sec=int(count/fps)
                        desc=f'Video  |  {sec//3600:02d}:{sec//60%60:02d}:{sec%60:02d}  |  {w} × {h}'
                except Exception: data=None; desc='Preview unavailable'
                if not self.cancel.is_set(): self.results.put((p,data,desc))
            self.results.put(None)
        threading.Thread(target=worker,daemon=True).start(); self.job=self.after(80,self.poll)

    def scroll(self,steps):
        self.canvas.yview_scroll(steps,'units'); return 'break'

    def select(self,p):
        self.selection.set(str(p)); self.update_selection()

    def update_selection(self):
        self.ok.configure(state='normal' if self.selection.get() else 'disabled')

    def poll(self):
        self.job=None
        try:
            for _ in range(8):
                result=self.results.get_nowait()
                if result is None:return
                p,data,desc=result; pic,meta=self.rows[p]; meta.configure(text=desc)
                if data:
                    self.photos[p]=tk.PhotoImage(master=self,data=data,format='PPM'); pic.configure(image=self.photos[p],text='')
                else:pic.configure(text='No preview')
        except queue.Empty:pass
        self.job=self.after(80,self.poll)

    def accept(self,p):
        # Validate before closing; an invalid file leaves the picker available.
        if self.chosen(p):self.destroy()

    def browse(self):
        kinds=[('Videos','*.mp4 *.mov *.avi *.mkv *.webm')]
        if self.role=='bg':kinds.insert(0,('Video or picture','*.mp4 *.mov *.avi *.mkv *.webm *.png *.jpg *.jpeg *.bmp *.webp'))
        p=filedialog.askopenfilename(parent=self,title=self.title(),initialdir=str(self.folder),filetypes=kinds)
        if p:self.accept(Path(p))

    def cleanup(self,event):
        if event.widget is self:
            self.cancel.set()
            if self.job is not None:
                try:self.after_cancel(self.job)
                except tk.TclError:pass
                self.job=None


def quarter_rect(width,height,corner):
    """Fill a corner quadrant, rounded to the encoder's even-pixel grid."""
    if corner not in ('tl','tr','bl','br'):
        raise ValueError('Unknown corner preset.')
    width,height=width//2*2,height//2*2
    if min(width,height)<2:raise ValueError('Background is too small.')
    w,h=max(2,width//4*2),max(2,height//4*2)
    return (width-w if corner[1]=='r' else 0,height-h if corner[0]=='b' else 0,w,h)


def available_work_area(window):
    """Return the usable monitor bounds, excluding the Windows taskbar."""
    try:
        import sys
        if sys.platform=='win32':
            import ctypes
            from ctypes import wintypes
            class MonitorInfo(ctypes.Structure):
                _fields_=[('cbSize',wintypes.DWORD),('rcMonitor',wintypes.RECT),
                          ('rcWork',wintypes.RECT),('dwFlags',wintypes.DWORD)]
            user=ctypes.WinDLL('user32',use_last_error=True)
            user.MonitorFromWindow.argtypes=[wintypes.HWND,wintypes.DWORD]
            user.MonitorFromWindow.restype=wintypes.HANDLE
            user.GetMonitorInfoW.argtypes=[wintypes.HANDLE,ctypes.POINTER(MonitorInfo)]
            user.GetMonitorInfoW.restype=wintypes.BOOL
            info=MonitorInfo();info.cbSize=ctypes.sizeof(info)
            monitor=user.MonitorFromWindow(window.winfo_id(),2)
            if monitor and user.GetMonitorInfoW(monitor,ctypes.byref(info)):
                r=info.rcWork;return r.left,r.top,r.right,r.bottom
    except (OSError,AttributeError,ImportError,tk.TclError):pass
    return 0,0,window.winfo_screenwidth(),window.winfo_screenheight()-40




class OverlayDialog(tk.Toplevel):
    def __init__(self,parent,path,save):
        self.clicked=Path(path)
        role=preferred_overlay_role(self.clicked)
        self.bg=self.clicked if role=='bg' else None
        self.fg=self.clicked if role=='fg' else None
        frame=read_frame(self.clicked); info=media_info(self.clicked)
        self.bg_frame=frame if self.bg else None; self.fg_frame=frame if self.fg else None
        self.bg_info=info if self.bg else None; self.fg_info=info if self.fg else None
        self.bg_photo=None; self.fg_photo=None; self.mapping=None
        self.rect=None; self.selected=False; self.key_mode='move'; self.drag=None
        self.w=self.h=0
        self.undo_stack=[]; self.redo_stack=[]; self.drag_before=None
        self.audio=AudioPlayback(); self.preview_job=None; self.preview_readers={}; self.preview_active=False; self.preview_frame=None; self.preview_photo=None; self.preview_epoch=0; self.preview_index=-1
        super().__init__(parent)
        self.withdraw()
        self.title('Overlay video')
        self.configure(bg=BG); self.transient(parent.winfo_toplevel())
        left,top,right,bottom=available_work_area(parent.winfo_toplevel())
        # Leave room for the native title bar and window borders, even at high DPI.
        scale=max(1.0,float(self.tk.call('tk','scaling'))/1.333)
        max_w=max(260,right-left-24); max_h=max(240,bottom-top-round(64*scale))
        self.work_area=(left,top,right,bottom); self.window_scale=scale
        self.max_editor_size=(max_w,max_h)
        # A compact, fixed-control layout. Only the preview gets surplus space.
        self.maxsize(max_w,max_h)
        style=ttk.Style(self)
        style.configure('OverlayCompact.TButton',font=('Segoe UI',10),padding=(6,3))
        style.configure('OverlayCompact.TLabel',font=('Segoe UI',10))
        style.configure('OverlayCompact.TCombobox',font=('Segoe UI',10),padding=2)
        self.side_layout=max_w>=round(860*scale)
        shell=ttk.Frame(self,padding=(12,8)); shell.pack(fill='both',expand=True)
        controls=ttk.Frame(shell); controls.pack(side='bottom',fill='x',pady=(4,0)); self.controls=controls
        body=ttk.Frame(shell); body.pack(fill='both',expand=True); self.body=body
        body.columnconfigure(0,weight=1); body.rowconfigure(3,weight=1)
        self.title_label=ttk.Label(body,text='Overlay video',font=('Segoe UI',15,'bold')); self.title_label.grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,2))
        self.names={}; self.media_labels=[]
        for index,(key,label) in enumerate([('bg','Background'),('fg','Video on top')],1):
            row=ttk.Frame(body); row.grid(row=index,column=0,columnspan=2,sticky='ew',pady=2); row.columnconfigure(1,weight=1)
            ttk.Label(row,text=label,width=13,style='OverlayCompact.TLabel').grid(row=0,column=0,sticky='w')
            source=getattr(self,key)
            var=tk.StringVar(value=source.name if source else ('Choose a background…' if key=='bg' else 'Choose a video on top…')); self.names[key]=var
            ttk.Button(row,text='Choose…',style='OverlayCompact.TButton',command=lambda k=key:self.choose(k)).grid(row=0,column=2,sticky='e')
            name_label=ttk.Label(row,textvariable=var,style='OverlayCompact.TLabel',width=1); name_label.grid(row=0,column=1,sticky='ew',padx=(0,6))
            self.media_labels.append(name_label)
        self.preview_area=ttk.Frame(body,width=1,height=1); self.preview_area.grid(row=3,column=0,sticky='nsew',pady=3)
        self.canvas=tk.Canvas(self.preview_area,bg=BG,highlightthickness=0,takefocus=True,height=1,width=1)
        self.preview_area.bind('<Configure>',self.fit_content)
        self.canvas.bind('<Configure>',lambda e:self.render())
        self.canvas.bind('<ButtonPress-1>',self.start_drag)
        self.canvas.bind('<B1-Motion>',self.move_drag)
        self.canvas.bind('<ButtonRelease-1>',self.end_drag)
        self.canvas.bind('<Motion>',self.hover)
        for key,dx,dy in [('Left',-2,0),('Right',2,0),('Up',0,-2),('Down',0,2)]:
            self.canvas.bind('<'+key+'>',lambda e,a=dx,b=dy:self.arrow(a,b))
        instruction_row=ttk.Frame(body); instruction_row.grid(row=4,column=0,columnspan=2,sticky='ew'); self.instruction_row=instruction_row
        self.preview_button=ttk.Button(instruction_row,text='Preview Change',style='OverlayCompact.TButton',state='disabled',command=self.toggle_preview)
        self.preview_button.pack(side='right',padx=(10,0),anchor='center')
        instructions=ttk.Frame(instruction_row); instructions.pack(side='left',fill='x',expand=True)
        for text in ('Click or drag the overlay to move it; drag handles to resize.',
                     'Arrow keys move the selected area or handle.'):
            ttk.Label(instructions,text=text,style='OverlayCompact.TLabel').pack(anchor='w')
        panel=tk.Frame(body,bg='#1c2737',padx=6,pady=4); panel.grid(row=3 if self.side_layout else 5,column=1 if self.side_layout else 0,columnspan=1 if self.side_layout else 2,sticky='nsew' if self.side_layout else 'ew',padx=(6,0) if self.side_layout else 0,pady=(4,2))
        panel.columnconfigure(0,weight=1); panel.columnconfigure(1,weight=0); self.panel=panel
        self.start_time=tk.StringVar(master=self,value='0')
        left=tk.Frame(panel,bg='#1c2737'); self.timing_panel=left; left.grid(row=0,column=0,sticky='nsew',padx=(0,6))
        tk.Label(left,text='Overlay timing',bg='#1c2737',fg='#f1f5f9',font=('Segoe UI',10,'bold')).pack(anchor='w')
        self.timing_text=tk.StringVar(master=self,value='Choose a background to set the overlay start.')
        self.timing_labels=[tk.Label(left,textvariable=self.timing_text,bg='#1c2737',fg='#cbd5e1',justify='left',font=('Segoe UI',9),wraplength=310),tk.Label(left,text='Drag to set start; hover for frames.',bg='#1c2737',fg='#aab9ca',justify='left',font=('Segoe UI',9),wraplength=310)]
        for label in self.timing_labels:label.pack(anchor='w',pady=(1,0))
        audio_row=tk.Frame(left,bg='#1c2737'); audio_row.pack(anchor='w',pady=(2,0))
        tk.Label(audio_row,text='Audio:',bg='#1c2737',fg='#f1f5f9').pack(side='left',padx=(0,6))
        self.audio_mode=tk.StringVar(master=self,value='Background'); self.last_audio_mode='Background'
        audio_choice=ttk.Combobox(audio_row,textvariable=self.audio_mode,values=('Background','Overlay','Both'),state='readonly',width=13,style='OverlayCompact.TCombobox')
        audio_choice.pack(side='left'); audio_choice.bind('<<ComboboxSelected>>',self.audio_changed)
        presets=tk.Frame(panel,bg='#1c2737'); self.corner_panel=presets; presets.grid(row=1 if self.side_layout else 0,column=0 if self.side_layout else 1,columnspan=2 if self.side_layout else 1,sticky='ew' if self.side_layout else 'ne',pady=(4,0) if self.side_layout else 0)
        tk.Label(presets,text='Quick corner presets',bg='#1c2737',fg='#f1f5f9',font=('Segoe UI',10,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,4))
        self.preset_buttons=[]
        for i,(corner,label) in enumerate([('tl','Top left'),('tr','Top right'),('bl','Bottom left'),('br','Bottom right')]):
            presets.columnconfigure(i%2,weight=1,uniform='corners')
            button=ttk.Button(presets,text=label,style='OverlayCompact.TButton',state='disabled',command=lambda c=corner:self.preset(c))
            button.grid(row=1+i//2,column=i%2,sticky='ew',padx=2,pady=2); self.preset_buttons.append(button)
        locks=ttk.Frame(left); locks.pack(anchor='w',fill='x',pady=(2,0))
        self.aspect_ratio=tk.BooleanVar(master=self,value=False); self.locked_ratio=1.
        self.aspect_button=AspectRatioButton(locks,self.aspect_ratio,self.lock_rectangle)
        self.aspect_button.pack(anchor='w'); self.aspect_button.configure(state='disabled')
        self.custom_presets=SpatialPresets(panel,self,'overlay',self.apply_custom_preset); self.custom_presets.grid(row=2 if self.side_layout else 1,column=0,columnspan=2,sticky='ew',pady=(3,0))
        for button in self.custom_presets.buttons: button.configure(style='OverlayCompact.TButton',width=1)
        self.timeline=OverlayTimeline(body if self.side_layout else panel,self); self.timeline.grid(row=5 if self.side_layout else 2,column=0,columnspan=2,sticky='ew',pady=(3,0))
        self.info=ttk.Label(body,text='',style='OverlayCompact.TLabel'); self.info.grid(row=6,column=0,columnspan=2,sticky='w')
        ttk.Button(controls,text='Cancel',style='OverlayCompact.TButton',command=self.destroy).pack(side='left')
        self.undo_button=ttk.Button(controls,text='Undo Change',style='OverlayCompact.TButton',state='disabled',command=self.undo); self.undo_button.pack(side='left',padx=(8,4))
        self.redo_button=ttk.Button(controls,text='Redo Change',style='OverlayCompact.TButton',state='disabled',command=self.redo); self.redo_button.pack(side='left')
        self.save_button=ttk.Button(controls,text='Save overlay copy',style='OverlayCompact.TButton',state='disabled',command=lambda:self.finish(save)); self.save_button.pack(side='right')
        self.timeline.set_media(self.bg,self.bg_info,self.fg,self.fg_info)
        self.update_timing()
        self.bind('<Control-z>',lambda e:self.undo()); self.bind('<Control-y>',lambda e:self.redo())
        self.update_idletasks()
        self.refit_media()
        self.bind('<Destroy>',self.preview_cleanup,add='+')

    def preferred_size(self):
        max_w,max_h=self.max_editor_size
        mw,mh=self.bg_info[2:4] if self.bg_info else (16,9)
        # Measure the actual widgets (including font/DPI), not a fixed guess.
        self.update_idletasks()
        chrome=self.body.winfo_reqheight()+self.controls.winfo_reqheight()+20
        min_w=min(max_w,max(round(660*self.window_scale),self.body.winfo_reqwidth()+24,self.controls.winfo_reqwidth()+24))
        if self.side_layout:
            panel_h=self.panel.winfo_reqheight()+6
            panel_w=self.panel.winfo_reqwidth()+6
            chrome=max(1,chrome-panel_h)
            preview_h=max(1,max_h-chrome)
            min_w=min(max_w,max(min_w,panel_w+round(170*self.window_scale)+24))
            width=min(max_w,max(min_w,panel_w+round(preview_h*mw/mh)+24))
            height=min(max_h,chrome+max(panel_h,min(preview_h,round(max(1,width-panel_w-24)*mh/mw))))
            min_h=min(max_h,chrome+max(panel_h,96))
        else:
            preview_h=max(1,min(round(max_h*.55),max_h-chrome))
            width=min(max_w,max(min_w,round(preview_h*mw/mh)+24))
            height=min(max_h,chrome+min(preview_h,round((width-24)*mh/mw)))
            min_h=min(max_h,chrome+min(96,preview_h))
        self.minsize(min_w,min_h)
        return width,height

    def refit_media(self):
        width,height=self.preferred_size()
        place_media_window(self,width,height,self.work_area,self.window_scale)
        self.fit_content()

    def schedule_layout(self,event=None):
        self.fit_content()

    def fit_content(self,event=None):
        if not self.winfo_exists():return
        w,h=self.preview_area.winfo_width(),self.preview_area.winfo_height()
        if min(w,h)<2:return
        mw,mh=self.bg_info[2:4] if self.bg_info else (16,9)
        dw,dh=fit_dimensions(w,h,mw/mh)
        self.canvas.place(relx=.5,rely=.5,anchor='center',width=dw,height=dh)

    def choose(self,key):
        self.stop_preview()
        OverlayMediaPicker(self,self.clicked.parent,key,getattr(self,key),lambda path:self.use_media(key,path))

    def use_media(self,key,path):
        self.stop_preview()
        try:
            path=Path(path); info=media_info(path) if key=='bg' else video_info(path); frame=read_frame(path)
        except Exception as exc:
            messagebox.showerror('Overlay',str(exc),parent=self);return False
        before=self.snapshot()
        setattr(self,key,path); setattr(self,key+'_info',info); setattr(self,key+'_frame',frame); self.names[key].set(path.name)
        if self.bg is not None and self.fg is not None:
            self.save_button.configure(state='normal')
            for button in self.preset_buttons:button.configure(state='normal')
            self.reset()
            self.set_timeline_start(float(self.start_time.get()),max(1,float(self.start_time.get())+self.fg_info[1]/self.fg_info[0]))
        else:
            self.rect=None
            for button in self.preset_buttons:button.configure(state='disabled')
            self.render()
        self.aspect_button.configure(state='normal' if self.rect is not None else 'disabled')
        self.custom_presets.refresh()
        self.timeline.set_media(self.bg,self.bg_info,self.fg,self.fg_info); self.update_timing(); self.remember(before); self.schedule_layout()
        if key=='bg' and before[0]!=path:self.refit_media()
        return True

    def reset(self):
        if self.bg is None or self.fg is None:return
        _,_,bw,bh=self.bg_info; _,_,fw,fh=self.fg_info
        self.w,self.h,ow,oh,x,y=overlay_geometry(bw,bh,fw,fh,40,100,100)
        self.rect=(x,y,ow,oh); self.locked_ratio=ow/oh; self.selected=False; self.key_mode='move'; self.drag=None
        self.render()

    def apply_custom_preset(self,rect):
        if self.bg is None or self.fg is None:return
        self.stop_preview(); before=self.snapshot()
        self.rect=rect; self.locked_ratio=rect[2]/rect[3]; self.selected=True; self.key_mode='move'; self.drag=None
        self.canvas.focus_set(); self.draw_rect(); self.remember(before)

    def preset(self,corner):
        if self.bg is None or self.fg is None:return
        self.stop_preview()
        before=self.snapshot()
        self.rect=quarter_rect(self.w,self.h,corner)
        self.locked_ratio=self.rect[2]/self.rect[3]
        self.selected=True; self.key_mode='move'; self.drag=None
        self.canvas.focus_set(); self.draw_rect(); self.remember(before)

    def render(self):
        if self.preview_active:
            self.render_preview();return
        cw,ch=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(cw,ch)<2:return
        self.canvas.delete('all'); self.mapping=None
        if self.bg_frame is None:
            self.canvas.create_text(cw/2,ch/2,text='Choose a background to preview the overlay',fill='white',width=max(100,cw-20));return
        if self.rect is None:
            h,w=self.bg_frame.shape[:2]
            scale=min(cw/w,ch/h); dw,dh=max(1,round(w*scale)),max(1,round(h*scale))
            self.bg_photo=tk.PhotoImage(data=image_data(self.bg_frame,dw,dh),format='PPM',master=self)
            self.canvas.create_image(cw/2,ch/2,image=self.bg_photo,anchor='center')
            return
        scale=min(cw/self.w,ch/self.h); dw,dh=max(1,round(self.w*scale)),max(1,round(self.h*scale))
        ox,oy=(cw-dw)/2,(ch-dh)/2
        self.mapping=ox,oy,dw/self.w,dh/self.h
        self.bg_photo=tk.PhotoImage(data=image_data(cv2.resize(self.bg_frame,(dw,dh)),dw,dh),format='PPM',master=self)
        self.canvas.create_image(ox,oy,image=self.bg_photo,anchor='nw')
        self.draw_rect()

    def draw_rect(self):
        if self.mapping is None:return
        ox,oy,sx,sy=self.mapping; x,y,w,h=self.rect
        l,t,r,b=ox+round(x*sx),oy+round(y*sy),ox+round((x+w)*sx),oy+round((y+h)*sy)
        self.canvas.delete('overlay')
        dw,dh=max(1,round(r-l)),max(1,round(b-t))
        self.fg_photo=tk.PhotoImage(data=image_data(cv2.resize(self.fg_frame,(dw,dh)),dw,dh),format='PPM',master=self)
        self.canvas.create_image(l,t,image=self.fg_photo,anchor='nw',tags='overlay')
        if self.selected:
            self.canvas.create_rectangle(l,t,r,b,outline='#70e5a5',width=2,tags='overlay')
            for mode,hx,hy in self.handles():
                fill='#ffffff' if mode==self.key_mode else '#70e5a5'
                self.canvas.create_rectangle(hx-4,hy-4,hx+4,hy+4,fill=fill,outline='#163d2c',tags='overlay')
        self.info.configure(text=f'Overlay: {w} × {h} pixels  |  Position: {x}, {y}')

    handles=CropDialog.handles
    point=CropDialog.point
    lock_rectangle=CropDialog.lock_rectangle
    adjust_rectangle=CropDialog.adjust_rectangle

    def hit(self,e):
        if self.mapping is None:return None
        if self.selected:
            mode=CropDialog.hit(self,e)
            if mode!='draw':return mode
        ox,oy,sx,sy=self.mapping; x,y,w,h=self.rect
        if ox+x*sx<=e.x<=ox+(x+w)*sx and oy+y*sy<=e.y<=oy+(y+h)*sy:return 'move'
        return None

    def hover(self,e):
        if self.drag is not None:return
        mode=self.hit(e)
        cursor={'move':'fleur','n':'sb_v_double_arrow','s':'sb_v_double_arrow','w':'sb_h_double_arrow','e':'sb_h_double_arrow'}.get(mode,'sizing' if mode else 'arrow')
        try:self.canvas.configure(cursor=cursor)
        except tk.TclError:self.canvas.configure(cursor='arrow')

    def start_drag(self,e):
        self.stop_preview()
        if self.mapping is None:return
        self.canvas.focus_set()
        mode=self.hit(e); self.selected=mode is not None; self.drag=None
        self.drag_before=None
        if mode:
            self.drag_before=self.snapshot()
            self.key_mode=mode; self.drag=(mode,self.point(e),self.rect)
        self.draw_rect()

    def move_drag(self,e):
        if self.drag is None:return
        mode,(x,y),original=self.drag; xx,yy=self.point(e)
        self.rect=self.adjust_rectangle(original,mode,xx-x,yy-y); self.draw_rect()

    def end_drag(self,e):
        if self.drag is not None:self.move_drag(e)
        self.drag=None; self.hover(e)
        if self.drag_before is not None:self.remember(self.drag_before)
        self.drag_before=None

    def arrow(self,dx,dy):
        self.stop_preview()
        if self.drag is None and self.selected and self.rect is not None:
            before=self.snapshot()
            self.rect=self.adjust_rectangle(self.rect,self.key_mode,dx,dy); self.draw_rect(); self.remember(before)
        return 'break'

    def audio_changed(self,event=None):
        self.stop_preview()
        before=(*self.snapshot()[:4],self.last_audio_mode)
        self.last_audio_mode=self.audio_mode.get(); self.remember(before)

    def snapshot(self):
        # Keep only paths, rectangle and time in history; decode media again if needed.
        return (self.bg,self.fg,self.rect,float(self.start_time.get()),self.audio_mode.get())

    def remember(self,before):
        if before==self.snapshot():return
        self.undo_stack.append(before); self.undo_stack=self.undo_stack[-100:]
        self.redo_stack.clear(); self.history_buttons()

    def history_buttons(self):
        self.undo_button.configure(state='normal' if self.undo_stack else 'disabled')
        self.redo_button.configure(state='normal' if self.redo_stack else 'disabled')

    def restore(self,state):
        self.stop_preview()
        bg,fg,rect,start,audio=state; media_changed=(bg,fg)!=(self.bg,self.fg)
        old_size=self.bg_info[2:4] if self.bg_info else None
        try:
            if bg!=self.bg:
                bi=media_info(bg) if bg else None; bf=read_frame(bg) if bg else None
            else:bi,bf=self.bg_info,self.bg_frame
            if fg!=self.fg:fi,ff=(video_info(fg),read_frame(fg)) if fg else (None,None)
            else:fi,ff=self.fg_info,self.fg_frame
        except Exception as exc:
            messagebox.showerror('Undo / redo',str(exc),parent=self);return False
        self.bg,self.fg,self.bg_info,self.fg_info,self.bg_frame,self.fg_frame=bg,fg,bi,fi,bf,ff
        self.audio_mode.set(audio); self.last_audio_mode=audio
        self.rect=rect; self.locked_ratio=rect[2]/rect[3] if rect else 1.; self.aspect_button.configure(state='normal' if rect else 'disabled'); self.start_time.set(str(start)); self.drag=None; self.drag_before=None; self.selected=rect is not None; self.key_mode='move'
        self.names['bg'].set(bg.name if bg else 'Choose a background…'); self.names['fg'].set(fg.name if fg else 'Choose a video on top…')
        self.w,self.h=(bi[2]//2*2,bi[3]//2*2) if bi else (0,0)
        for button in self.preset_buttons:button.configure(state='normal' if bg and fg else 'disabled')
        self.custom_presets.refresh()
        if media_changed:self.timeline.set_media(bg,bi,fg,fi)
        self.update_timing(); self.timeline.draw(); self.render(); self.schedule_layout()
        if bg is None or fg is None:self.info.configure(text='')
        if old_size!=(bi[2:4] if bi else None):self.refit_media()
        return True

    def undo(self):
        if self.undo_stack:
            current=self.snapshot()
            if self.restore(self.undo_stack[-1]):self.redo_stack.append(current);self.undo_stack.pop();self.history_buttons()
        return 'break'

    def redo(self):
        if self.redo_stack:
            current=self.snapshot()
            if self.restore(self.redo_stack[-1]):self.undo_stack.append(current);self.redo_stack.pop();self.history_buttons()
        return 'break'

    def timeline_fps(self):
        return self.fg_info[0] if self.bg is None or is_still(self.bg) else self.bg_info[0]

    def set_timeline_start(self,value,span):
        self.stop_preview()
        if self.bg is None or self.fg is None:return
        bg_duration=None if is_still(self.bg) else self.bg_info[1]/self.bg_info[0]
        fg_duration=self.fg_info[1]/self.fg_info[0]
        value=clamp_start(value,bg_duration,self.timeline_fps(),span,fg_duration)
        self.start_time.set(str(value));self.update_timing();self.timeline.draw()

    def timing_values(self):
        ff,fc,_,_=self.fg_info; bf,bc,_,_=self.bg_info
        return overlay_timing(self.start_time.get(),fc/ff,None if is_still(self.bg) else bc/bf,ff if is_still(self.bg) else bf)

    def update_timing(self):
        if self.bg is None:
            self.timing_text.set('Choose a background to set the overlay start.'); self.save_button.configure(state='disabled');self.preview_button.configure(state='disabled');return
        if self.fg is None:
            self.timing_text.set('Choose a video on top to set the overlay start.'); self.save_button.configure(state='disabled');self.preview_button.configure(state='disabled');return
        try:
            start,length,output=self.timing_values()
        except ValueError as exc:
            self.timing_text.set(str(exc)); self.save_button.configure(state='disabled');self.preview_button.configure(state='disabled'); return
        self.timing_text.set(f'Start: {start:.3f}s  |  Visible: {length:.3f}s  |  Output: {output:.3f}s')
        self.save_button.configure(state='normal')
        self.preview_button.configure(state='normal')

    def toggle_preview(self):
        if self.preview_active:
            self.stop_preview();return
        if self.bg is None or self.rect is None:return
        try:
            self.preview_start,self.preview_length,self.preview_duration=self.timing_values()
            self.preview_fps=self.timeline_fps()
            for role,path,info in [('bg',self.bg,self.bg_info),('fg',self.fg,self.fg_info)]:
                if role=='bg' and is_still(path):continue
                cap=cv2.VideoCapture(str(path))
                self.preview_readers[role]=[cap,info,-1,None]
                if not cap.isOpened():raise ValueError('Cannot open '+role+' for preview.')
            try:self.audio.overlay(self.bg,self.fg,self.preview_start,self.preview_length,self.preview_duration,self.audio_mode.get())
            except Exception as exc:print('Audio preview:',exc)
            self.preview_active=True; self.preview_epoch=time.monotonic();self.preview_index=-1;self.preview_drain_deadline=None;self.preview_fallback_epoch=None
            self.preview_button.configure(text='Stop Preview')
            self.timeline.hide_preview()
            self.preview_tick()
        except Exception as exc:
            self.stop_preview();messagebox.showerror('Preview Change',str(exc),parent=self)

    def preview_source(self,role,seconds):
        if role=='bg' and role not in self.preview_readers:return self.bg_frame
        cap,info,last,frame=self.preview_readers[role]
        fps,count,_,_=info
        index=max(0,min(count-1,int(seconds*fps+1e-7)))
        if last==index and frame is not None:return frame
        if index!=last+1:cap.set(cv2.CAP_PROP_POS_FRAMES,index)
        ok,frame=cap.read()
        if not ok:raise ValueError('Cannot decode '+role+' preview frame.')
        self.preview_readers[role][2:]=[index,frame]
        return frame

    def preview_tick(self):
        self.preview_job=None
        if not self.preview_active:return
        try:
            now=time.monotonic(); audio_pos=self.audio.position()
            if audio_pos is None:elapsed=now-self.preview_epoch
            elif self.audio.busy():elapsed=audio_pos
            else:
                if self.preview_fallback_epoch is None:self.preview_fallback_epoch=now-audio_pos
                elapsed=max(audio_pos,now-self.preview_fallback_epoch)
            if elapsed>=self.preview_duration and self.preview_index>=0:
                if self.preview_drain_deadline is None:self.preview_drain_deadline=time.monotonic()+5
                if self.audio.busy() and time.monotonic()<self.preview_drain_deadline:
                    self.timeline.playback_time=self.preview_duration;self.timeline.draw()
                    self.info.configure(text=f'Preview: {self.preview_duration:.2f} / {self.preview_duration:.2f} seconds')
                    self.preview_job=self.after(20,self.preview_tick);return
                self.stop_preview();return
            index=min(max(0,math.ceil(self.preview_duration*self.preview_fps)-1),int(elapsed*self.preview_fps))
            if index!=self.preview_index:
                t=index/self.preview_fps;self.preview_index=index
                bg=self.preview_source('bg',t)
                fg=self.preview_source('fg',t-self.preview_start) if self.preview_start<=t<self.preview_start+self.preview_length else None
                self.preview_frame=(bg,fg)
                self.render_preview()
                self.timeline.playback_time=t;self.timeline.draw()
                self.info.configure(text=f'Preview: {t:.2f} / {self.preview_duration:.2f} seconds')
            delay=8
            self.preview_job=self.after(delay,self.preview_tick)
        except Exception as exc:
            self.stop_preview();messagebox.showerror('Preview Change',str(exc),parent=self)

    def render_preview(self):
        if self.preview_frame is None:return
        cw,ch=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(cw,ch)<2:return
        scale=min(cw/self.w,ch/self.h);dw,dh=max(1,round(self.w*scale)),max(1,round(self.h*scale))
        bg,fg=self.preview_frame
        composite=cv2.resize(bg,(dw,dh))
        if fg is not None:
            x,y,w,h=self.rect
            l,t,r,b=round(x*dw/self.w),round(y*dh/self.h),round((x+w)*dw/self.w),round((y+h)*dh/self.h)
            if r>l and b>t:composite[t:b,l:r]=cv2.resize(fg,(r-l,b-t))
        self.preview_photo=tk.PhotoImage(data=image_data(composite,dw,dh),format='PPM',master=self)
        self.canvas.delete('all');self.mapping=None
        self.canvas.create_image(cw/2,ch/2,image=self.preview_photo,anchor='center')

    def stop_preview(self,restore=True):
        self.audio.stop()
        was_active=self.preview_active; self.preview_active=False
        if self.preview_job is not None:
            try:self.after_cancel(self.preview_job)
            except tk.TclError:pass
            self.preview_job=None
        for cap,_,_,_ in self.preview_readers.values():cap.release()
        self.preview_readers.clear();self.preview_frame=None;self.preview_photo=None
        if restore and was_active:
            self.preview_button.configure(text='Preview Change')
            self.timeline.playback_time=None;self.timeline.draw();self.render()

    def preview_cleanup(self,event):
        if event.widget is self:self.stop_preview(restore=False)

    def finish(self,save):
        self.stop_preview()
        if self.bg is None or self.rect is None:return
        try:start,length,_=self.timing_values()
        except ValueError as exc:
            messagebox.showerror('Overlay timing',str(exc),parent=self); return
        paths=[self.clicked,self.bg,self.fg]; vals=(*self.rect,start,self.audio_mode.get()); self.destroy(); save(paths,vals)
