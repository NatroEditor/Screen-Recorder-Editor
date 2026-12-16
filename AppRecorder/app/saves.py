"""Local recording gallery and save manager. No capture or network access."""
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import threading
import queue
import cv2
import numpy as np
import math
import tempfile
import shutil
import time
from video_tools import VideoPlayer, edit_video, video_info, speed_duration, speed_output_frames, SPEED_MIN, SPEED_MAX
from clipboard_file import copy_video_to_clipboard
from audio_tools import has_audio
from merge_seek import merge_join_times
from spatial_tools import CropDialog, OverlayDialog

BG = '#111827'
MUTED = '#9ca3af'


def recordings(folder):
    if not str(folder).strip():
        return []
    try:
        rows = [(p.stat().st_mtime, p) for p in Path(folder).expanduser().iterdir()
                if p.is_file() and p.suffix.lower() == '.mp4' and not p.name.endswith('.part.mp4')]
        return [p for _, p in sorted(rows, reverse=True)]
    except OSError:
        return []


def thumbnail(path, width=244, height=138):
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        duration = count / fps if fps > 0 and count > 0 else 0
        if count > 5:
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(int(count / 4), 90))
        ok, frame = cap.read()
        if not ok:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok:
            return None, duration
        h, w = frame.shape[:2]
        scale = min(width / w, height / h)
        frame = cv2.resize(frame, (max(1, int(w*scale)), max(1, int(h*scale))), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        return f'P6\n{w} {h}\n255\n'.encode() + rgb.tobytes(), duration
    finally:
        cap.release()


def describe(path, duration=0):
    try: size = path.stat().st_size / (1024*1024)
    except OSError: size = 0
    # Keep sub-second edits distinguishable instead of showing all as 00:00.
    centis = max(0, round(duration*100)); sec, frac = divmod(centis,100)
    return f'{sec//3600:02d}:{sec//60%60:02d}:{sec%60:02d}.{frac:02d}  |  {size:.1f} MB'


class SpeedDialog(tk.Toplevel):
    """Change playback rate or output duration; keep the fields linked."""
    def __init__(self, parent, path, save):
        self.fps, self.frames, _, _ = video_info(path)
        self.original = self.frames / self.fps
        super().__init__(parent)
        self.title('Change Speed'); self.configure(bg=BG)
        self.transient(parent.winfo_toplevel()); self.resizable(False, False)
        self.save = save; self.syncing = False; self.factor = None
        self.duration_var = tk.StringVar(value=self.format_number(self.original))
        self.factor_var = tk.StringVar(value='1')
        self.feedback = tk.StringVar()
        self.preserve_pitch = tk.BooleanVar(value=True)
        body = ttk.Frame(self, padding=18); body.pack(fill='both', expand=True)
        ttk.Label(body, text='Change Speed', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(body, text=Path(path).name, wraplength=440, style='Hint.TLabel').pack(anchor='w', pady=(5,12))
        ttk.Label(body, text=f'Original duration: {self.format_number(self.original)} seconds').pack(anchor='w', pady=(0,8))
        fields = ttk.Frame(body); fields.pack(fill='x')
        for i, (label, var, unit) in enumerate((('New duration',self.duration_var,'seconds'),('Speed multiplier',self.factor_var,'x'))):
            ttk.Label(fields,text=label).grid(row=i,column=0,sticky='w',pady=4)
            ttk.Entry(fields,textvariable=var,width=16).grid(row=i,column=1,sticky='ew',padx=8,pady=4)
            ttk.Label(fields,text=unit).grid(row=i,column=2,sticky='w')
        fields.columnconfigure(1,weight=1)
        ttk.Label(body,text='Speed presets').pack(anchor='w',pady=(12,4))
        presets=ttk.Frame(body); presets.pack(fill='x')
        for i, factor in enumerate((2,4,8)):
            presets.columnconfigure(i,weight=1)
            ttk.Button(presets,text=f'{factor}x',command=lambda f=factor:self.factor_var.set(str(f))).grid(row=0,column=i,sticky='ew',padx=(0,5) if i<2 else (0,0))
        ttk.Checkbutton(body,text='Preserve audio pitch',variable=self.preserve_pitch).pack(anchor='w',pady=(10,0))
        ttk.Label(body,text='Audio follows video speed. Edit either field to update the other.\n0.125x–8x; 1x is original speed.',style='Hint.TLabel',wraplength=440).pack(anchor='w',pady=(12,4))
        ttk.Label(body,textvariable=self.feedback,wraplength=440).pack(anchor='w',pady=(2,10))
        buttons=ttk.Frame(body); buttons.pack(fill='x')
        ttk.Button(buttons,text='Back',command=self.destroy).pack(side='left')
        ttk.Button(buttons,text='Reset',command=self.reset).pack(side='left',padx=(6,0))
        self.save_button=ttk.Button(buttons,text='Save speed copy',command=self.commit); self.save_button.pack(side='right')
        self.factor_var.trace_add('write',lambda *_:self.sync('factor'))
        self.duration_var.trace_add('write',lambda *_:self.sync('duration'))
        self.sync('factor')
        self.bind('<Escape>',lambda _:self.destroy())
        self.bind('<Return>',lambda _:self.commit())
        self.grab_set()

    @staticmethod
    def format_number(value):
        return f'{value:.9g}'

    def sync(self, source):
        if self.syncing: return
        self.syncing=True
        other=self.duration_var if source=='factor' else self.factor_var
        try:
            value=float((self.factor_var if source=='factor' else self.duration_var).get())
            if not math.isfinite(value) or value<=0:
                raise ValueError('Enter a positive number.')
            factor=value if source=='factor' else self.original/value
            # Show the linked result even when it lies outside supported limits.
            other.set(self.format_number(self.original/factor if source=='factor' else factor))
            # Tolerate display rounding at an exact range endpoint only.
            if abs(factor-SPEED_MIN)<1e-9: factor=SPEED_MIN
            if abs(factor-SPEED_MAX)<1e-8: factor=SPEED_MAX
            target=speed_output_frames(self.original,factor,self.fps)/self.fps
            self.factor=factor
            self.feedback.set(f'Estimated output: {self.format_number(target)} seconds')
            self.save_button.state(['!disabled'])
        except (ValueError,OverflowError,ZeroDivisionError) as exc:
            self.factor=None
            self.feedback.set(str(exc) if str(exc).startswith(('Speed','The result','Enter')) else 'Enter a valid positive number.')
            self.save_button.state(['disabled'])
            if not isinstance(exc,ValueError) or not str(exc).startswith(('Speed','The result')):
                other.set('')
        finally: self.syncing=False

    def reset(self):
        # Reuse the existing linked-field validation and refresh both values.
        self.factor_var.set('1')

    def commit(self):
        if self.factor is None: return
        factor=self.factor
        preserve_pitch=self.preserve_pitch.get()
        self.destroy(); self.save(factor,preserve_pitch)


def remove_preview_folder(folder):
    # Windows can briefly hold the MP4 open while the audio decoder exits.
    # Retry in a worker rather than blocking the UI.
    def cleanup():
        for _ in range(20):
            try: shutil.rmtree(folder); return
            except FileNotFoundError: return
            except OSError: time.sleep(.15)
    try: shutil.rmtree(folder)
    except FileNotFoundError: pass
    except OSError: threading.Thread(target=cleanup,daemon=True).start()


class MergeDialog(tk.Toplevel):
    """Select recordings, play a temporary merged preview, then export a copy."""
    def __init__(self, parent, first, options, save):
        super().__init__(parent)
        self.first=first; self.options=list(options); self.order=[first]
        self.save=save; self.previewing=False; self.photos={}; self.rows={}
        self.preview_task=None; self.preview_poll=None; self.preview_player=None; self.preview_ready=None
        self.results=queue.Queue(); self.cancel=threading.Event(); self.job=None; self.metadata={}
        self.title('Merge recordings'); self.geometry('820x590'); self.minsize(570,400)
        self.transient(parent.winfo_toplevel()); self.configure(bg=BG)
        body=ttk.Frame(self,padding=14); body.pack(fill='both',expand=True)
        self.heading=ttk.Label(body,font=('Segoe UI',15,'bold')); self.heading.pack(anchor='w')
        self.hint=ttk.Label(body,wraplength=700); self.hint.pack(anchor='w',pady=(4,10))
        area=ttk.Frame(body); area.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(area,bg=BG,highlightthickness=0)
        self.canvas.pack(side='left',fill='both',expand=True)
        self.bar=ttk.Scrollbar(area,orient='vertical',command=self.scroll); self.bar.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=self.scroll_position)
        self.items=ttk.Frame(self.canvas)
        window=self.canvas.create_window((0,0),window=self.items,anchor='nw')
        self.items.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(window,width=e.width))
        self.canvas.bind('<MouseWheel>',self.wheel)
        self.footer=ttk.Frame(body); self.footer.pack(fill='x',pady=(10,0))
        self.count=ttk.Label(body,style='Hint.TLabel'); self.count.pack(anchor='w',pady=(6,0))
        self.loading_label=tk.Label(body,text='',bg=BG,fg='#ff5555',font=('Segoe UI',18,'bold'),anchor='w',width=23)
        self.loading_started=0.0
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.bind('<Destroy>',self.on_destroy,add='+')
        self.draw(); self.grab_set()
        def work():
            for p in self.options:
                if self.cancel.is_set(): break
                try: data,duration=thumbnail(p,144,81)
                except Exception: data,duration=None,0
                if self.cancel.is_set(): break
                self.results.put((p,data,duration))
        threading.Thread(target=work,daemon=True).start()
        self.job=self.after(80,self.poll)

    def scroll_position(self,first,last):
        self.bar.set(first,last)
        if self.preview_task is not None: self.bar.state(['disabled'])

    def scroll(self,*args):
        if self.preview_task is None: self.canvas.yview(*args)

    def wheel(self,event):
        if self.preview_task is None: self.canvas.yview_scroll(-int(event.delta/120),'units')
        return 'break'

    def poll(self):
        self.job=None
        try:
            for _ in range(8):
                p,data,duration=self.results.get_nowait()
                self.metadata[p]=duration
                if data:
                    try: self.photos[p]=tk.PhotoImage(master=self,data=data,format='PPM')
                    except tk.TclError: pass
                if p in self.rows: self.update_row(p)
        except queue.Empty: pass
        self.job=self.after(80,self.poll)

    def update_row(self,p):
        pic,meta,number=self.rows[p]
        if p in self.photos: pic.configure(image=self.photos[p],text='')
        if p in self.metadata: meta.configure(text=describe(p,self.metadata[p]))
        number.configure(text=f'#{self.order.index(p)+1}' if p in self.order else '—')

    def choose(self,p,selected):
        if self.preview_task is not None: return
        if selected and p not in self.order: self.order.append(p)
        elif not selected and p in self.order: self.order.remove(p)
        self.update_selection()

    def update_selection(self):
        for p in self.rows: self.update_row(p)
        if self.preview_task is not None:
            status='Preparing merged preview…'
        elif self.preview_ready is not None:
            status='Preview ready — click Preview to watch again.'
        else:
            status=f'{len(self.order)} clips selected'
        self.count.configure(text=status)
        self.next_button.configure(state='normal' if len(self.order)>=2 and self.preview_task is None else 'disabled')

    def move(self,p,direction):
        if self.preview_task is not None: return
        i=self.order.index(p); j=i+direction
        if 0<=j<len(self.order):
            self.clear_preview()
            self.order[i],self.order[j]=self.order[j],self.order[i]
            self.draw(keep_scroll=True)

    def show_preview(self):
        if self.preview_task is not None or len(self.order)<2: return
        self.previewing=True; self.draw(); self.prepare_preview()

    def prepare_preview(self):
        if self.preview_task is not None or self.preview_ready is not None or len(self.order)<2: return
        order=self.order[:]
        if any(not p.is_file() for p in order):
            messagebox.showerror('Merge preview','A selected recording no longer exists.',parent=self); return
        try: folder=Path(tempfile.mkdtemp(prefix='AppRecorderMerge-'))
        except OSError as exc:
            messagebox.showerror('Merge preview',str(exc),parent=self); return
        task={'folder':folder,'lock':threading.Lock(),'done':False,'cancelled':False,'result':None}
        self.preview_task=task; self.loading_started=time.monotonic(); self.draw(keep_scroll=True)
        def work():
            try:
                infos=[video_info(p) for p in order]
                joins=merge_join_times([n/f for f,n,_,_ in infos],infos[0][0],any(has_audio(p) for p in order))
                result=(edit_video('merge',order,output_path=folder/'Merge preview.mp4'),None,joins)
            except Exception as exc: result=(None,str(exc),())
            with task['lock']:
                task['result']=result; task['done']=True
                if task['cancelled']: remove_preview_folder(folder)
        threading.Thread(target=work,daemon=False).start()
        self.preview_poll=self.after(100,self.poll_preview)

    def poll_preview(self):
        self.preview_poll=None
        task=self.preview_task
        if task is None: return
        with task['lock']:
            result=task['result'] if task['done'] else None
        if result is None:
            self.animate_loading()
            self.preview_poll=self.after(100,self.poll_preview); return
        path,error,joins=result
        if error:
            self.clear_preview(); self.draw(keep_scroll=True)
            messagebox.showerror('Merge preview failed',error,parent=self); return
        self.preview_task=None
        self.preview_ready=(task['folder'],path,joins)
        self.draw(keep_scroll=True)
        self.play_preview()

    def play_preview(self):
        if self.preview_task is not None or self.preview_player is not None: return
        if self.preview_ready is None:
            self.prepare_preview(); return
        _,path,joins=self.preview_ready
        try:
            player=VideoPlayer(self,path,display_name='Merged clip preview',join_times=joins)
            self.preview_player=player
            def finished(event):
                if event.widget is not player or self.preview_player is not player: return
                self.preview_player=None
                if self.winfo_exists():
                    self.grab_set(); self.draw(keep_scroll=True)
            player.bind('<Destroy>',finished,add='+')
            player.grab_set(); player.lift(); player.focus_set()
            self.count.configure(text='Playing merged preview. Close playback to edit or save.')
        except Exception as exc:
            self.clear_preview(); self.draw(keep_scroll=True)
            messagebox.showerror('Merge preview failed',str(exc),parent=self)

    def animate_loading(self):
        if self.preview_task is None: return
        dots=1+int((time.monotonic()-self.loading_started)/0.35)%3
        self.loading_label.configure(text='LOADING VIDEO ' + '. '*dots)

    def clear_preview(self):
        if self.preview_poll is not None:
            try: self.after_cancel(self.preview_poll)
            except tk.TclError: pass
            self.preview_poll=None
        player=self.preview_player; self.preview_player=None
        if player is not None and player.winfo_exists(): player.close()
        ready=self.preview_ready; self.preview_ready=None
        if ready is not None: remove_preview_folder(ready[0])
        task=self.preview_task; self.preview_task=None
        if task is not None:
            with task['lock']:
                task['cancelled']=True
                if task['done']: remove_preview_folder(task['folder'])

    def back(self):
        if self.preview_task is not None: return
        self.clear_preview(); self.previewing=False; self.draw()

    def draw(self,keep_scroll=False):
        top=self.canvas.yview()[0] if keep_scroll else 0
        for child in self.items.winfo_children(): child.destroy()
        for child in self.footer.winfo_children(): child.destroy()
        self.rows={}; self.vars={}
        self.heading.configure(text='Preview merge — clip order' if self.previewing else 'Select recordings to merge')
        self.hint.configure(text='Clips play from top to bottom. Preview opens automatically when ready. Changing the order requires a new preview.' if self.previewing else 'Select recordings below. The video you right-clicked is selected initially; you can unselect it. Clips are numbered in selection order.')
        paths=self.order[:] if self.previewing else self.options
        for i,p in enumerate(paths):
            row=ttk.Frame(self.items,padding=(2,7)); row.pack(fill='x')
            row.columnconfigure(3,weight=1)
            if not self.previewing:
                var=self.vars[p]=tk.BooleanVar(master=self,value=p in self.order)
                check=ttk.Checkbutton(row,variable=var,command=lambda p=p,v=var:self.choose(p,v.get()))
                check.grid(row=0,column=0,rowspan=2,sticky='w',padx=(0,5))
            number=ttk.Label(row,width=4,font=('Segoe UI',12,'bold')); number.grid(row=0,column=1,rowspan=2,sticky='w')
            pic=tk.Label(row,text='Loading…',bg='#263244',fg='white',width=144,height=81)
            # A label with a fixed-size image placeholder avoids text-unit sizing.
            placeholder=tk.PhotoImage(master=self,width=144,height=81); placeholder.put('#263244',to=(0,0,144,81))
            pic.configure(image=placeholder,compound='center',width=144,height=81); pic.placeholder=placeholder
            pic.grid(row=0,column=2,rowspan=2,padx=(0,10))
            name=ttk.Label(row,text=p.name,wraplength=370); name.grid(row=0,column=3,sticky='sw')
            meta=ttk.Label(row,text='Loading details…',style='Hint.TLabel'); meta.grid(row=1,column=3,sticky='nw')
            self.rows[p]=(pic,meta,number); self.update_row(p)
            if self.previewing:
                arrows=ttk.Frame(row); arrows.grid(row=0,column=4,rowspan=2,padx=(4,0))
                ttk.Button(arrows,text='↑',width=3,command=lambda p=p:self.move(p,-1),state='normal' if i>0 and self.preview_task is None else 'disabled').pack(pady=1)
                ttk.Button(arrows,text='↓',width=3,command=lambda p=p:self.move(p,1),state='normal' if i<len(paths)-1 and self.preview_task is None else 'disabled').pack(pady=1)
            else:
                def flip(event,p=p,var=var):
                    var.set(not var.get()); self.choose(p,var.get())
                for widget in (pic,name,meta,number,row): widget.bind('<Button-1>',flip)
            for widget in (row,pic,name,meta,number): widget.bind('<MouseWheel>',self.wheel)
            ttk.Separator(self.items).pack(fill='x')
        locked=self.preview_task is not None
        self.bar.state(['disabled'] if locked else ['!disabled'])
        self.back_button=ttk.Button(self.footer,text='Back' if self.previewing else 'Cancel',command=self.back if self.previewing else self.close,state='disabled' if locked else 'normal')
        self.back_button.pack(side='left')
        self.next_button=ttk.Button(self.footer,text='Save Merge' if self.previewing else 'Preview',command=self.finish if self.previewing else self.show_preview)
        self.next_button.pack(side='right')
        if self.previewing:
            self.preview_button=ttk.Button(self.footer,text='Loading Preview…' if self.preview_task is not None else 'Preview',command=self.play_preview,state='normal' if self.preview_task is None else 'disabled')
            self.preview_button.pack(side='right',padx=8)
        self.update_selection()
        if self.preview_task is not None:
            self.loading_label.pack(fill='x',pady=(4,0),before=self.footer)
            self.animate_loading()
        else:
            self.loading_label.pack_forget()
        self.update_idletasks(); self.canvas.yview_moveto(top)

    def finish(self):
        if self.preview_task is not None: return
        order=self.order[:]
        if len(order)<2: return
        if any(not p.is_file() for p in order):
            messagebox.showerror('Merge','A selected recording no longer exists.',parent=self); return
        self.close(); self.save(order)

    def on_destroy(self,event):
        if event.widget is self:
            self.clear_preview()
            self.cancel.set()
            if self.job is not None:
                try: self.after_cancel(self.job)
                except tk.TclError: pass
                self.job=None

    def close(self):
        if self.preview_task is not None: return
        self.clear_preview(); self.cancel.set(); self.destroy()



class Gallery(ttk.Frame):
    def __init__(self, parent, changed=lambda:None, active=lambda:False):
        super().__init__(parent, padding=(14,0,0,0))
        self.changed=changed; self.active=active; self.busy=False; self.player=None; self.menu=None; self.merge_dialog=None
        self.generation = 0
        self._signature = None
        self.results = queue.Queue()
        self.cancel = None
        self.images = []
        self.scale_factor=1.0; self.scaled_cards=[]
        self.layout_busy=lambda: False; self._scale_job=None; self._pending_scale=[]; self._scale_labels=[]; self._scroll_job=None; self._last_scroll_region=None
        self.enabled = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        ttk.Label(self, text='Saved recordings', font=('Segoe UI', 13, 'bold')).grid(row=0,column=0,sticky='w')
        self.hint = ttk.Label(self, text='Click a picture to play.', style='Hint.TLabel')
        self.hint.grid(row=1,column=0,sticky='w',pady=(2,8))
        self.canvas = tk.Canvas(self, background=BG, highlightthickness=0, width=270)
        self.canvas.grid(row=2,column=0,sticky='nsew')
        bar = ttk.Scrollbar(self, orient='vertical',command=self.canvas.yview)
        bar.grid(row=2,column=1,sticky='ns')
        self.canvas.configure(yscrollcommand=bar.set)
        self.items = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window((0,0),window=self.items,anchor='nw')
        self.items.bind('<Configure>',self._queue_scroll_region)
        self.canvas.bind('<Configure>',self._canvas_width)
        self.canvas.bind('<MouseWheel>',self.wheel)
        self.after(100,self.poll)

    def _queue_scroll_region(self,event=None):
        if self._scroll_job is None: self._scroll_job=self.after_idle(self._update_scroll_region)

    def _update_scroll_region(self):
        self._scroll_job=None
        region=self.canvas.bbox('all')
        if region!=self._last_scroll_region:
            self.canvas.configure(scrollregion=region or (0,0,0,0)); self._last_scroll_region=region

    @staticmethod
    def thumbnail_pixels(data):
        # Gallery's worker already produced an RGB PPM. Keep its pixel data
        # rather than decoding the same thumbnail on every resize.
        magic, dimensions, depth, pixels=data.split(b'\n',3)
        w,h=map(int,dimensions.split())
        if magic!=b'P6' or depth!=b'255' or min(w,h)<1 or len(pixels)!=w*h*3:
            raise ValueError('Invalid thumbnail data')
        return np.frombuffer(pixels,dtype=np.uint8).reshape(h,w,3)

    def thumbnail_size(self,frame):
        h,w=frame.shape[:2]; scale=min(244*self.scale_factor/w,138*self.scale_factor/h)
        return max(1,round(w*scale)),max(1,round(h*scale))

    def scaled_photo(self,frame):
        w,h=self.thumbnail_size(frame)
        if frame.shape[1::-1]!=(w,h):
            frame=cv2.resize(frame,(w,h),interpolation=cv2.INTER_AREA if w<frame.shape[1] else cv2.INTER_LINEAR)
        return tk.PhotoImage(master=self,data=f'P6\n{w} {h}\n255\n'.encode()+frame.tobytes(),format='PPM')

    def set_scale(self,scale):
        if self.scale_factor==scale: return
        self.scale_factor=scale
        width=round(270*scale); padding=round(14*scale)
        if getattr(self,'_requested_width',None)!=width:
            self.canvas.configure(width=width); self._requested_width=width
        if getattr(self,'_requested_padding',None)!=padding:
            self.configure(padding=(padding,0,0,0)); self._requested_padding=padding
        wrap=round(245*scale)
        for name in self._scale_labels:
            if getattr(name,'_applied_wrap',None)!=wrap:
                name.configure(wraplength=wrap); name._applied_wrap=wrap
        # Scale visible thumbnails first; amortize the remainder over UI
        # updates. Keep one scheduled worker instead of restarting it.
        top=self.canvas.canvasy(0); bottom=top+self.canvas.winfo_height()
        def priority(card):
            pic,_=card; y=pic.master.winfo_y()+pic.winfo_y()
            return 0 if y<bottom and y+pic.winfo_height()>top else 1
        self._pending_scale=sorted(self.scaled_cards,key=priority)
        if self._pending_scale and self._scale_job is None: self._scale_job=self.after(1,self._scale_next)

    def _canvas_width(self,event):
        if getattr(self,'_last_canvas_width',None)!=event.width:
            self._last_canvas_width=event.width
            self.canvas.itemconfigure(self.window,width=event.width)

    def _scale_next(self):
        self._scale_job=None
        if not self._pending_scale: return
        if not self.winfo_ismapped():
            self._scale_job=self.after(150,self._scale_next); return
        pic,frame=self._pending_scale.pop(0)
        if pic.winfo_exists():
            try:
                size=self.thumbnail_size(frame)
                if (pic.photo.width(),pic.photo.height())!=size:
                    cache=getattr(pic,'_resize_cache',None)
                    if cache is None: cache=pic._resize_cache={}
                    previous=(pic.photo.width(),pic.photo.height()); cache[previous]=pic.photo
                    photo=cache.pop(size,None)
                    if photo is None: photo=self.scaled_photo(frame)
                    while len(cache)>3: cache.pop(next(iter(cache)))
                    pic.configure(image=photo); pic.photo=photo
            except (tk.TclError,cv2.error,ValueError): pass
        if self._pending_scale: self._scale_job=self.after(12,self._scale_next)

    def wheel(self,event):
        self.canvas.yview_scroll(-int(event.delta/120),'units')
        return 'break'

    def clear(self):
        self._signature = None
        self.generation += 1
        if self.cancel: self.cancel.set()
        self.images.clear(); self.scaled_cards.clear(); self._pending_scale.clear(); self._scale_labels.clear()
        if self._scale_job is not None:
            self.after_cancel(self._scale_job); self._scale_job=None
        for w in self.items.winfo_children(): w.destroy()
        self.canvas.yview_moveto(0)

    def disable(self):
        self.close_player()
        self.enabled = False
        # Do not discard previews on navigation; any existing decode job can
        # finish while this page is hidden. Refresh checks for changed files.

    def prepare_folder(self, folder):
        # Never flash another profile’s recordings during a page change.
        if self._signature is not None and self._signature[0]!=str(Path(folder).expanduser()):
            self.clear()
            self.hint.configure(text='Loading recordings…')

    def refresh(self, folder):
        if not self.enabled: return
        paths = recordings(folder)
        entries=[]
        for path in paths:
            try:
                stat=path.stat(); entries.append((str(path),stat.st_size,stat.st_mtime_ns))
            except OSError: continue
        signature=(str(Path(folder).expanduser()),tuple(entries))
        if signature==self._signature: return
        self.clear()
        self._signature=signature
        self.hint.configure(text=f'{len(paths)} saved • right-click a video')
        if not paths:
            ttk.Label(self.items,text='No saved recordings yet.',style='Hint.TLabel').pack(anchor='w',pady=10)
            return
        generation = self.generation
        cancel = self.cancel = threading.Event()
        # Decode on a worker so the recorder remains responsive. Limit previews
        # to the latest 20; the save manager shows every recording.
        def work():
            for path in paths[:20]:
                if cancel.is_set(): break
                try: data, duration = thumbnail(path,488,276)
                except Exception: data, duration = None, 0
                if cancel.is_set(): break
                self.results.put((generation,path,data,duration))
        threading.Thread(target=work,daemon=True).start()
        if len(paths)>20: self.hint.configure(text=f'Latest 20 of {len(paths)} saves')

    def poll(self):
        if self.layout_busy():
            self.after(100,self.poll); return
        try:
            for _ in range(4):
                generation,path,data,duration = self.results.get_nowait()
                if generation != self.generation: continue
                card=ttk.Frame(self.items,padding=(0,0,0,12))
                card.pack(fill='x')
                if data:
                    try:
                        frame=self.thumbnail_pixels(data)
                        photo=self.scaled_photo(frame)
                        pic=tk.Label(card,image=photo,bg=BG,cursor='hand2'); pic.photo=photo
                        self.scaled_cards.append((pic,frame))
                        pic.pack(anchor='w'); self.bind_card(pic,path)
                    except (tk.TclError,cv2.error,ValueError): data=None
                if not data:
                    button=ttk.Button(card,text='Play recording',command=lambda p=path:self.play(p)); button.pack(anchor='w'); self.bind_card(button,path,click=False)
                name=ttk.Label(card,text=path.name,wraplength=round(245*self.scale_factor),cursor='hand2')
                name._scale_wrap=245; name._applied_wrap=round(245*self.scale_factor); self._scale_labels.append(name); name.pack(anchor='w'); self.bind_card(name,path)
                meta=ttk.Label(card,text=describe(path,duration),style='Hint.TLabel'); meta.pack(anchor='w'); self.bind_card(meta,path); self.bind_card(card,path)
        except queue.Empty: pass
        self.after(100,self.poll)


    def bind_card(self,widget,path,click=True):
        if click: widget.bind('<Button-1>',lambda e,p=path:self.play(p))
        widget.bind('<Button-3>',lambda e,p=path:self.context(e,p))
        widget.bind('<MouseWheel>',self.wheel)

    def context(self,event,path):
        if self.menu is not None:
            try: self.menu.destroy()
            except tk.TclError: pass
        menu=self.menu=tk.Menu(self,tearoff=False)
        state='disabled' if self.busy or self.active() else 'normal'
        for label,action in [('Copy',self.copy),('Trim',self.trim),('Merge',self.merge),('Change Speed',self.speed),('Overlay',self.overlay),('Crop',self.crop)]:
            menu.add_command(label=label,command=lambda p=path,a=action:a(p),state=state)
        menu.add_separator()
        menu.add_command(label='Delete Audio',command=lambda p=path:self.delete_audio(p),
                         state=state,foreground='#c62828',activeforeground='#b91c1c',
                         activebackground='#fee2e2')
        menu.add_separator()
        menu.add_command(label='Delete',command=lambda p=path:self.delete(p),
                         state=state,foreground='#c62828',activeforeground='#b91c1c',
                         activebackground='#fee2e2')
        try: menu.tk_popup(event.x_root,event.y_root)
        finally: menu.grab_release()
        return 'break'

    def close_player(self):
        if self.player is not None and self.player.winfo_exists(): self.player.close()
        self.player=None

    def play(self,path):
        if self.busy: return
        self.close_player()
        try: self.player=VideoPlayer(self,path)
        except Exception as exc: messagebox.showerror('Play recording',str(exc),parent=self)

    def can_edit(self,path):
        if self.busy or self.active():
            messagebox.showinfo('Edit recording','Stop recording or wait for the current export to finish.',parent=self); return False
        if not path.is_file():
            messagebox.showerror('Edit recording','That recording no longer exists.',parent=self); self.changed(); return False
        return True

    def trim(self,path):
        if not self.can_edit(path): return
        self.close_player()
        try: self.player=VideoPlayer(self,path,trim_callback=lambda a,b:self.export('trim',[path],(a,b)))
        except Exception as exc: messagebox.showerror('Trim',str(exc),parent=self)

    def crop(self,path):
        if not self.can_edit(path): return
        self.close_player()
        try: CropDialog(self,path,lambda rect:self.export('crop',[path],rect))
        except Exception as exc: messagebox.showerror('Crop',str(exc),parent=self)

    def overlay(self,path):
        if not self.can_edit(path): return
        self.close_player()
        try: OverlayDialog(self,path,lambda paths,vals:self.export('overlay',paths,vals))
        except Exception as exc: messagebox.showerror('Overlay',str(exc),parent=self)

    def copy(self,path):
        try:
            copy_video_to_clipboard(path,self.winfo_toplevel().winfo_id())
            self.hint.configure(text='Video copied to clipboard — Ctrl+V to paste')
        except Exception as exc:
            messagebox.showerror('Copy video',str(exc),parent=self)

    def delete_audio(self,path):
        if not self.can_edit(path): return
        try:
            if not has_audio(path):
                messagebox.showinfo('Delete Audio','This recording already has no audio track.',parent=self); return
        except Exception as exc:
            messagebox.showerror('Delete Audio',str(exc),parent=self); return
        self.export('delete audio',[path])

    def delete(self,path):
        if not self.can_edit(path): return
        if not messagebox.askyesno('Delete recording',f'Permanently delete this recording?\n\n{path.name}',parent=self): return
        if not self.can_edit(path): return
        self.close_player()
        try: path.unlink()
        except OSError as exc: messagebox.showerror('Delete',str(exc),parent=self); return
        self.changed()

    def speed(self,path):
        if not self.can_edit(path): return
        self.close_player()
        try: SpeedDialog(self,path,lambda factor,pitch:self.export('speed',[path],(factor,pitch)))
        except Exception as exc: messagebox.showerror('Change Speed',str(exc),parent=self)

    def merge(self,path):
        if not self.can_edit(path): return
        options=[p for p in recordings(path.parent) if p!=path]
        if not options:
            messagebox.showinfo('Merge','No other recordings in this folder.',parent=self); return
        self.close_player()
        self.merge_dialog=MergeDialog(self, path, [path]+options,
                    lambda order:self.export('merge',order))
        dialog=self.merge_dialog
        def clear_dialog(event):
            if event.widget is dialog and self.merge_dialog is dialog: self.merge_dialog=None
        dialog.bind('<Destroy>',clear_dialog,add='+')

    def export(self,kind,paths,values=()):
        if not self.can_edit(paths[0]): return
        self.close_player(); self.busy=True
        job=tk.Toplevel(self); job.title('Saving edited recording'); job.geometry('410x135'); job.transient(self.winfo_toplevel()); job.configure(bg=BG)
        body=ttk.Frame(job,padding=16); body.pack(fill='both',expand=True)
        ttk.Label(body,text='Removing audio…' if kind=='delete audio' else 'Exporting '+kind+' video…').pack(anchor='w'); ttk.Label(body,text='The original recordings will not change.').pack(anchor='w',pady=4)
        progress=ttk.Progressbar(body,mode='indeterminate'); progress.pack(fill='x',pady=6); progress.start(15)
        job.protocol('WM_DELETE_WINDOW',lambda:None)
        results=queue.Queue()
        def work():
            try: results.put((edit_video(kind,paths,values),None))
            except Exception as exc: results.put((None,str(exc)))
        def poll():
            try: dest,error=results.get_nowait()
            except queue.Empty: job.after(100,poll); return
            self.busy=False; progress.stop(); job.destroy(); self.changed()
            if error: messagebox.showerror('Export failed',error,parent=self)
            elif kind=='speed':
                # Refresh first, then offer playback of the exact output, not the source.
                if messagebox.askyesno('Saved speed copy',dest.name+'\n\nWatch the newly edited video now?',parent=self):
                    self.play(dest)
            else: messagebox.showinfo('Saved edited copy',dest.name,parent=self)
        threading.Thread(target=work,daemon=False).start(); job.after(100,poll)
