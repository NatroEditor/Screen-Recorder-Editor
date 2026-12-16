"""Two aligned video tracks with thumbnail strips and a hover frame preview."""
import math
import queue
import threading
import tkinter as tk
import cv2
from jump_scroll import DragGate
from video_tools import image_data, is_still, read_frame


def frame_at(path, seconds):
    if is_still(path):
        return read_frame(path)
    cap=cv2.VideoCapture(str(path))
    try:
        fps=cap.get(cv2.CAP_PROP_FPS); count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or fps<=0 or count<=0: raise ValueError('Cannot read preview.')
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(count-1,max(0,int(seconds*fps))))
        ok,frame=cap.read()
        if not ok: raise ValueError('Cannot read preview frame.')
        return frame
    finally: cap.release()


def timeline_span(background, foreground, start):
    # A still background has no fixed end. Leave extra room to delay the clip.
    return max(.001, background if background is not None else max(foreground*2, start+foreground*1.25, 1))


def clamp_start(value, background, fps, span, foreground):
    limit=max(0,background-1/fps) if background is not None else max(0,span- min(foreground,1/fps))
    return min(limit,max(0,round(value,3)))


def time_label(t):
    minutes,seconds=divmod(max(0,t),60)
    return f'{int(minutes):02d}:{seconds:06.3f}'


class OverlayTimeline(tk.Frame):
    LEFT=94; RIGHT=12
    def __init__(self,parent,owner):
        super().__init__(parent,bg='#1c2737')
        self.drag_gate=DragGate()
        self.owner=owner; self.playback_time=None; self.sources={}; self.photos={}; self.generation=0
        self.results=queue.Queue(); self.requests=queue.Queue(maxsize=1)
        self.cancel=threading.Event(); self.strip_cancel=threading.Event()
        self.hover_id=0; self.hover_key=None; self.drag=None; self.popup=None; self.preview_photo=None
        self.canvas=tk.Canvas(self,bg='#1c2737',height=128,highlightthickness=0,takefocus=True)
        self.canvas.pack(fill='x')
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Motion>',self.hover); self.canvas.bind('<Leave>',lambda e:self.hide_preview())
        self.canvas.bind('<ButtonPress-1>',self.press); self.canvas.bind('<B1-Motion>',self.move)
        self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<Left>',lambda e:self.nudge(-1)); self.canvas.bind('<Right>',lambda e:self.nudge(1))
        self.bind('<Destroy>',self.cleanup,add='+')
        threading.Thread(target=self.hover_worker,daemon=True).start()
        self.after(45,self.poll)

    def cleanup(self,event):
        if event.widget is not self:return
        self.cancel.set(); self.strip_cancel.set()
        self.hide_preview()

    def set_media(self,bg,bg_info,fg,fg_info):
        self.strip_cancel.set(); self.strip_cancel=threading.Event(); self.generation+=1
        self.sources={}; self.photos={}; self.drag=None; self.drag_gate.release(); self.hide_preview()
        if bg is not None:
            self.sources['bg']=(bg,None if is_still(bg) else bg_info[1]/bg_info[0])
        if fg is not None:self.sources['fg']=(fg,fg_info[1]/fg_info[0])
        def strips(sources,generation,cancel):
            for role,(path,duration) in sources.items():
                for i in range(8):
                    if cancel.is_set():return
                    try:
                        frame=frame_at(path,0 if duration is None else duration*i/8)
                        data=image_data(frame,66,36)
                        self.results.put(('strip',generation,role,i,data))
                    except Exception:break
        threading.Thread(target=strips,args=(dict(self.sources),self.generation,self.strip_cancel),daemon=True).start()
        self.draw()

    def hover_worker(self):
        while not self.cancel.is_set():
            try:job=self.requests.get(timeout=.2)
            except queue.Empty:continue
            generation,token,path,seconds=job
            try:data=image_data(frame_at(path,seconds),224,126)
            except Exception:data=None
            if not self.cancel.is_set():self.results.put(('hover',generation,token,data))

    def poll(self):
        changed=False
        try:
            while True:
                job=self.results.get_nowait(); kind,generation,*rest=job
                if generation!=self.generation:continue
                if kind=='strip':
                    role,i,data=rest
                    self.photos[role,i]=tk.PhotoImage(master=self,data=data,format='PPM'); changed=True
                elif kind=='hover':
                    token,data=rest
                    if token==self.hover_id and data is not None and self.popup is not None:
                        self.preview_photo=tk.PhotoImage(master=self,data=data,format='PPM')
                        self.popup_image.configure(image=self.preview_photo,text='')
        except queue.Empty:pass
        if changed:self.draw()
        if not self.cancel.is_set():self.after(45,self.poll)

    def geometry_data(self):
        start=float(self.owner.start_time.get()); fg=self.sources.get('fg',(None,1))[1]
        bg=self.sources.get('bg',(None,None))[1]
        span=self.drag[2] if self.drag else timeline_span(bg,fg,start)
        width=max(1,self.canvas.winfo_width()-self.LEFT-self.RIGHT)
        return start,fg,bg,span,width

    def draw(self):
        c=self.canvas;c.delete('all')
        start,fg,bg,span,width=self.geometry_data()
        px=lambda t:self.LEFT+t*width/span
        for i in range(5):
            t=span*i/4; x=px(t)
            c.create_line(x,20,x,125,fill='#344358')
            c.create_text(x,10,text=f'{t:.1f}s',anchor='w' if i==0 else 'e' if i==4 else 'center',fill='#cbd5e1',font=('Segoe UI',9))
        c.create_text(8,43,text='Background',anchor='w',fill='#e2e8f0')
        c.create_text(8,95,text='Overlay',anchor='w',fill='#e2e8f0')
        for role,y,begin,end,color in [('bg',24,0,span if bg is None else bg,'#41536c'),('fg',76,start,min(span,start+fg),'#235e88')]:
            c.create_rectangle(self.LEFT,y,self.LEFT+width,y+42,fill='#111827',outline='#344358')
            if role not in self.sources:continue
            x0,x1=px(begin),px(end)
            if x1<=x0:continue
            c.create_rectangle(x0,y,x1,y+42,fill=color,outline='#83b6e2' if role=='fg' else '#64748b',width=2)
            n=min(8,int((x1-x0-4)//70))
            for j in range(max(0,n)):
                fraction=(j+.5)/n
                # The foreground can extend beyond the end of a video background.
                if role=='fg':fraction*=max(0,end-begin)/fg
                index=min(7,int(fraction*8)); photo=self.photos.get((role,index))
                if photo is not None:c.create_image(x0+(j+.5)*(x1-x0)/n,y+21,image=photo)
            if n==0 and x1-x0>35:c.create_text((x0+x1)/2,y+21,text='Clip' if role=='fg' else 'Video',fill='white')
            if role=='fg':c.create_line(x0+2,y+4,x0+2,y+38,fill='#dbeafe',width=2)
        if 'bg' not in self.sources:c.create_text(self.LEFT+width/2,45,text='Choose background',fill='#aab9ca')
        if 'fg' not in self.sources:c.create_text(self.LEFT+width/2,97,text='Choose video on top',fill='#aab9ca')
        if self.playback_time is not None:
            x=px(self.playback_time);c.create_line(x,20,x,125,fill='#70e5a5',width=2)
        if self.hover_key is not None:
            _,t=self.hover_key;x=px(t)
            c.create_line(x,20,x,125,fill='#f8fafc',width=1,tags='playhead')

    def position(self,e):
        start,fg,bg,span,width=self.geometry_data()
        return min(span,max(0,(e.x-self.LEFT)*span/width))

    def hide_preview(self):
        self.hover_id+=1;self.hover_key=None
        if self.popup is not None:
            try:self.popup.destroy()
            except tk.TclError:pass
            self.popup=None
        try:self.canvas.delete('playhead')
        except tk.TclError:pass

    def track_at(self,e):
        if not self.LEFT <= e.x <= self.canvas.winfo_width()-self.RIGHT:return None
        return 'bg' if 24<=e.y<=66 else 'fg' if 76<=e.y<=118 else None

    def hover(self,e):
        if self.drag:return
        role=self.track_at(e)
        if role is not None and role not in self.sources:
            self.hide_preview(); self.canvas.configure(cursor='hand2'); return
        start,fg,bg,span,width=self.geometry_data(); t=self.position(e)
        if role not in self.sources or e.x<self.LEFT or (role=='fg' and not start<=t<start+fg) or (role=='bg' and bg is not None and t>bg):
            self.hide_preview(); self.canvas.configure(cursor='arrow');return
        self.canvas.configure(cursor='fleur' if role=='fg' and 'bg' in self.sources else 'arrow')
        path,duration=self.sources[role]; source_t=0 if duration is None else max(0,t-(start if role=='fg' else 0))
        key=(role,round(t,2)); old=self.hover_key; self.hover_key=key
        self.canvas.delete('playhead');self.canvas.create_line(e.x,20,e.x,125,fill='#f8fafc',tags='playhead')
        if self.popup is None:
            self.popup=tk.Toplevel(self);self.popup.overrideredirect(True);self.popup.configure(bg='#0b1220')
            self.popup_image=tk.Label(self.popup,bg='#0b1220',fg='white',text='Loading frame…');self.popup_image.pack(padx=3,pady=3)
            self.popup_text=tk.Label(self.popup,bg='#0b1220',fg='white');self.popup_text.pack()
        self.popup_text.configure(text=f'{time_label(t)}  |  {role.upper()} {time_label(source_t)}')
        self.popup.geometry(f'+{max(0,min(e.x_root-112,self.winfo_screenwidth()-236))}+{max(0,self.canvas.winfo_rooty()-163)}')
        if old==key:return
        self.hover_id+=1
        job=(self.generation,self.hover_id,path,source_t)
        try:self.requests.get_nowait()
        except queue.Empty:pass
        try:self.requests.put_nowait(job)
        except queue.Full:pass

    def press(self,e):
        self.canvas.focus_set();self.hide_preview()
        role=self.track_at(e)
        if role is not None and role not in self.sources:
            self.owner.choose(role)
            return 'break'
        if 'bg' not in self.sources or 'fg' not in self.sources or role!='fg':return
        start,fg,bg,span,width=self.geometry_data(); t=self.position(e)
        # Click empty space to set a start; drag the clip to preserve grab offset.
        offset=t-start if start<=t<start+fg else 0
        self.drag=(self.owner.snapshot(),offset,span)
        self.drag_gate.press(e)
        self.apply_position(e)

    def move(self,e):
        if self.drag_gate.ready(e):self.apply_position(e)

    def apply_position(self,e):
        if not self.drag:return
        _,offset,span=self.drag
        self.owner.set_timeline_start(self.position(e)-offset,span)

    def release(self,e):
        if not self.drag:return
        before,_,_=self.drag
        if self.drag_gate.ready(e):self.apply_position(e)
        self.drag_gate.release();self.drag=None
        self.owner.remember(before);self.draw()

    def nudge(self,direction):
        if 'bg' in self.sources and 'fg' in self.sources:
            before=self.owner.snapshot();start,fg,bg,span,width=self.geometry_data()
            self.owner.set_timeline_start(start+direction/self.owner.timeline_fps(),span)
            self.owner.remember(before)
        return 'break'
