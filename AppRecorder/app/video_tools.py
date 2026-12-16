"""Local MP4 playback and non-destructive editing of App Recorder's silent videos."""
from pathlib import Path
import math
import queue
import os
import subprocess
import shutil
import uuid
import time
import tkinter as tk
from tkinter import ttk, messagebox
import cv2
import imageio_ffmpeg
from audio_tools import has_audio, overlay_audio_graph, AudioPlayback
from merge_seek import MergeSeekBar

BG = '#111827'


def video_info(path):
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if not cap.isOpened() or not all(math.isfinite(x) and x > 0 for x in (fps, frames, w, h)):
            raise ValueError('Cannot read this recording.')
        return fps, int(frames), w, h
    finally:
        cap.release()


def image_data(frame, width, height):
    h,w = frame.shape[:2]
    scale = min(width/w, height/h)
    frame = cv2.resize(frame, (max(1,int(w*scale)),max(1,int(h*scale))), interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
    h,w = rgb.shape[:2]
    return f'P6\n{w} {h}\n255\n'.encode() + rgb.tobytes()



STILL_EXTENSIONS={'.png','.jpg','.jpeg','.bmp','.webp'}

def is_still(path):
    return Path(path).suffix.lower() in STILL_EXTENSIONS

def read_frame(path):
    if is_still(path):
        import numpy as np
        frame=cv2.imdecode(np.frombuffer(Path(path).read_bytes(),dtype=np.uint8),cv2.IMREAD_COLOR)
        if frame is None: raise ValueError('Cannot open this picture.')
        return frame
    cap=cv2.VideoCapture(str(path))
    try:
        ok,frame=cap.read()
        if not ok: raise ValueError('Cannot read the selected video.')
        return frame
    finally: cap.release()

def media_info(path):
    if is_still(path):
        h,w=read_frame(path).shape[:2]
        if min(w,h)<2: raise ValueError('Background image is too small.')
        return 0,1,w,h
    return video_info(path)

def overlay_geometry(bw,bh,fw,fh,size,x_percent,y_percent):
    size,x_percent,y_percent=map(float,(size,x_percent,y_percent))
    if not (10<=size<=100 and 0<=x_percent<=100 and 0<=y_percent<=100):
        raise ValueError('Invalid overlay size or position.')
    bw,bh=int(bw)//2*2,int(bh)//2*2
    if min(bw,bh,fw,fh)<2: raise ValueError('Video is too small.')
    scale=min(bw*size/100/fw,bh/fh)
    ow=max(2,int(fw*scale)//2*2); oh=max(2,int(fh*scale)//2*2)
    x=int((bw-ow)*x_percent/100)//2*2
    y=int((bh-oh)*y_percent/100)//2*2
    return bw,bh,ow,oh,x,y


def overlay_timing(start, foreground_duration, background_duration=None, fps=30):
    """Delay the overlay without changing its source duration or playback speed."""
    try:
        start=float(start)
    except (TypeError,ValueError):
        raise ValueError('Enter the overlay start time in seconds.') from None
    if not math.isfinite(start) or start<0:
        raise ValueError('Choose a non-negative start time.')
    length=foreground_duration if background_duration is None else min(foreground_duration,background_duration-start)
    if length+1e-6<1/fps:
        raise ValueError('Choose a start time that leaves at least one frame before the background ends.')
    output=start+foreground_duration if background_duration is None else background_duration
    return start,length,output


def copy_recording(path):
    """Duplicate a recording byte-for-byte, without overwriting existing files."""
    source = Path(path)
    if not source.is_file() or source.suffix.lower() != '.mp4':
        raise ValueError('The selected recording no longer exists.')
    temp = source.parent / ('.apprecorder-' + uuid.uuid4().hex + '.part.mp4')
    try:
        shutil.copyfile(source, temp)
        i = 1
        while True:
            suffix = '_copy' if i == 1 else f'_copy_{i}'
            dest = source.with_name(source.stem + suffix + '.mp4')
            if dest.exists():
                i += 1
                continue
            try:
                # Windows rename never overwrites; the UI serializes edits.
                temp.rename(dest)
                return dest
            except FileExistsError:
                i += 1
    finally:
        temp.unlink(missing_ok=True)


SPEED_MIN = 0.125
SPEED_MAX = 8.0


def speed_duration(duration, factor, fps):
    factor = float(factor)
    if not math.isfinite(factor) or not SPEED_MIN <= factor <= SPEED_MAX:
        raise ValueError('Speed must be between 0.125x and 8x.')
    target = duration / factor
    if target < 1 / fps - 1e-9:
        raise ValueError('The result must be at least one video frame long.')
    return target


def speed_output_frames(duration, factor, fps):
    return max(1, round(speed_duration(duration, factor, fps) * fps))


def tempo_stages(factor):
    """Keep each FFmpeg atempo stage in its high-quality 0.5–2 range."""
    stages = []
    while factor > 2:
        stages.append(2.0); factor /= 2
    while factor < 0.5:
        stages.append(0.5); factor /= 0.5
    stages.append(factor)
    return stages


def edit_video(kind, paths, values=(), *, output_path=None):
    """Write a new MP4 beside the clicked source; never overwrite originals."""
    paths = [Path(p) for p in paths]
    if not paths or any(not p.is_file() for p in paths):
        raise ValueError('A selected recording is missing.')
    fps, frames, w, h = video_info(paths[0])
    duration = frames/fps
    base = paths[0]
    label = {'trim':'trimmed','speed':'speed','merge':'merged','crop':'cropped','overlay':'overlay','delete audio':'no_audio'}[kind]
    dest = base.with_name(base.stem+'_'+label+'.mp4')
    i=2
    while dest.exists():
        dest=base.with_name(f'{base.stem}_{label}_{i}.mp4'); i+=1
    if output_path is not None:
        dest=Path(output_path)
        if dest.exists(): raise FileExistsError('Preview output already exists.')
    temp=dest.parent / ('.apprecorder-'+uuid.uuid4().hex+'.part.mp4')
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-nostdin','-n']
    audio=False
    if kind=='delete audio':
        cmd += ['-i',str(base),'-map','0:v:0']
    elif kind=='trim':
        start,end=map(float,values)
        if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end<=duration+0.001 and end-start>=1/fps-0.0001):
            raise ValueError('Choose a valid start and end, at least one frame apart.')
        cmd += ['-ss',str(start),'-i',str(base),'-t',str(end-start),'-map','0:v:0','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2']
        if has_audio(base): cmd += ['-map','0:a:0']; audio=True
    elif kind=='speed':
        factor=float(values[0])
        preserve_pitch=bool(values[1]) if len(values)>1 else True
        target=speed_duration(duration,factor,fps)
        # MP4 video duration is quantized to whole output frames. Clone a
        # little extra at the source tail, then trim to the requested count.
        out_frames=speed_output_frames(duration,factor,fps); output_duration=out_frames/fps
        cmd += ['-i',str(base),'-map','0:v:0','-vf',
                f'tpad=stop_mode=clone:stop_duration={max(2/fps,2*factor/fps):.9f},settb=AVTB,setpts=(PTS-STARTPTS)/{factor:.12g},fps={fps:.8f},trim=end_frame={out_frames},pad=ceil(iw/2)*2:ceil(ih/2)*2']
        if has_audio(base):
            # Normalize source audio to a known sample clock. Preserve pitch
            # by default; unchecking the option changes pitch with speed.
            if preserve_pitch:
                filters=','.join('atempo='+str(v) for v in tempo_stages(factor))
            else:
                filters=f'asetrate={round(48000*factor)},aresample=48000'
            filters='aresample=48000,asetpts=N/SR/TB,'+filters
            samples=round(output_duration*48000)
            cmd += ['-map','0:a:0','-af',filters+f',asetpts=N/SR/TB,apad,atrim=end_sample={samples},asetpts=N/SR/TB']; audio=True
    elif kind=='crop':
        x,y,cw,ch=map(int,values)
        if x<0 or y<0 or cw<2 or ch<2 or x+cw>w or y+ch>h or any(v%2 for v in (x,y,cw,ch)):
            raise ValueError('Choose a valid crop area at least 2 × 2 pixels.')
        cmd += ['-i',str(base),'-map','0:v:0','-vf',f'crop={cw}:{ch}:{x}:{y},setsar=1']
        if has_audio(base): cmd += ['-map','0:a:0']; audio=True
    elif kind=='overlay':
        if len(paths)!=3: raise ValueError('Select a background and a foreground video.')
        bg,fg=paths[1:]
        bf,_,bw,bh=media_info(bg)
        ff,fc,fw,fh=video_info(fg)
        still=is_still(bg)
        if len(values) in (4,5,6):
            x,y,ow,oh=map(int,values[:4])
            bw,bh=bw//2*2,bh//2*2
            if min(ow,oh)<2 or min(x,y)<0 or x+ow>bw or y+oh>bh or any(v%2 for v in (x,y,ow,oh)):
                raise ValueError('Choose a valid overlay rectangle inside the background.')
        else:
            bw,bh,ow,oh,x,y=overlay_geometry(bw,bh,fw,fh,*values)
        if still:
            fps=ff; duration=fc/ff
            cmd += ['-loop','1','-framerate',str(fps),'-i',str(bg)]
        else:
            fps,bcount,_,_=video_info(bg); duration=bcount/fps
            cmd += ['-i',str(bg)]
        start,length,duration=overlay_timing(values[4] if len(values)>=5 else 0,fc/ff,None if still else duration,fps)
        cmd += ['-i',str(fg)]
        graph=(f'[0:v:0]scale={bw}:{bh},setsar=1,setpts=PTS-STARTPTS[bg];'
               f'[1:v:0]trim=duration={length:.9f},scale={ow}:{oh},setsar=1,setpts=PTS-STARTPTS+{start:.9f}/TB[fg];'
               f'[bg][fg]overlay={x}:{y}:eof_action=pass:repeatlast=0:enable=\'gte(t,{start:.9f})*lt(t,{start+length:.9f})\'[out]')
        ag,ap=overlay_audio_graph(bg,fg,start,length,duration,values[5] if len(values)==6 else 'Background')
        if ap: graph+=';'+ag; audio=True
        cmd += ['-filter_complex_threads','1','-filter_complex',graph,'-map','[out]','-t',str(duration),'-r',str(fps)]
        if ap:cmd += ['-map',ap]
    elif kind=='merge':
        if len(paths)<2: raise ValueError('Choose another recording to merge.')
        w+=w%2; h+=h%2
        for p in paths: cmd += ['-i',str(p)]
        filters=[]
        for j in range(len(paths)):
            filters.append(f'[{j}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.8f},format=yuv420p,setpts=PTS-STARTPTS[v{j}]')
        audio=any(has_audio(p) for p in paths)
        if audio:
            for j,p in enumerate(paths):
                f,n,_,_=video_info(p); d=n/f
                src=f'[{j}:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad' if has_audio(p) else 'anullsrc=r=48000:cl=stereo'
                filters.append(src+f',atrim=duration={d:.9f}[a{j}]')
        filters.append(''.join(f'[v{j}]'+(f'[a{j}]' if audio else '') for j in range(len(paths)))+f'concat=n={len(paths)}:v=1:a={int(audio)}[out]'+('[aout]' if audio else ''))
        cmd += ['-filter_complex_threads','1','-filter_complex',';'.join(filters),'-map','[out]']
        if audio:cmd += ['-map','[aout]']
    cmd += (['-c:a','aac','-b:a','192k'] if audio else ['-an'])
    cmd += (['-c:v','copy'] if kind=='delete audio' else ['-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p'])
    cmd += ['-movflags','+faststart',str(temp)]
    try:
        result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode: raise RuntimeError(result.stderr.decode(errors='replace').strip()[-2500:] or 'Video export failed.')
        _, actual_frames, _, _ = video_info(temp)
        if kind=='speed' and actual_frames!=out_frames:
            raise RuntimeError('Speed export frame count did not match the requested duration.')
        if kind=='delete audio' and (has_audio(temp) or actual_frames!=frames):
            raise RuntimeError('Silent copy verification failed.')
        if audio and not has_audio(temp):
            raise RuntimeError('Export is missing its expected audio track.')
        # On Windows rename fails if the destination already exists; check on other systems too.
        if dest.exists(): raise FileExistsError('Output name is already in use. Try again.')
        temp.rename(dest)
        return dest
    finally:
        try: temp.unlink(missing_ok=True)
        except OSError: pass


def fit_dimensions(width,height,ratio):
    """Largest intact video rectangle in a bounded preview area."""
    width,height=max(1,int(width)),max(1,int(height))
    w=max(1,min(width,round(height*ratio)))
    h=max(1,min(height,round(w/ratio)))
    return w,h


def aspect_canvas(parent,width,height):
    """The video canvas itself follows the media ratio, not the window ratio."""
    area=ttk.Frame(parent,width=1,height=1)
    area.pack(fill='both',expand=True)
    canvas=tk.Canvas(area,bg=BG,highlightthickness=0,width=1,height=1)
    ratio=width/height
    def resize(event):
        w,h=fit_dimensions(event.width,event.height,ratio)
        canvas.place(relx=.5,rely=.5,anchor='center',width=w,height=h)
    area.bind('<Configure>',resize)
    return canvas


def place_media_window(window,width,height,area,scale):
    """Center in the current monitor, including monitors with negative origins."""
    left,top,right,bottom=area
    x=left+max(0,(right-left-width)//2)
    y=top+max(0,(bottom-top-height-round(40*scale))//2)
    window.geometry(f'{width}x{height}+{max(0,x)}+{max(0,y)}')
    window.deiconify(); window.update_idletasks()
    if os.name=='nt':
        try:
            import ctypes as C
            from ctypes import wintypes as W
            u=C.WinDLL('user32',use_last_error=True)
            u.GetAncestor.argtypes=[W.HWND,W.UINT]; u.GetAncestor.restype=W.HWND
            u.SetWindowPos.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT]; u.SetWindowPos.restype=W.BOOL
            hwnd=u.GetAncestor(window.winfo_id(),2) or window.winfo_id()
            u.SetWindowPos(hwnd,None,x,y,0,0,0x0001|0x0004|0x0010)
        except (OSError,AttributeError,tk.TclError): pass


def fit_video_dialog(window,parent,body,footer,header_labels,footer_labels,media_size,padding=24,minimum_width=420):
    """Reserve controls, then size the dialog around the intact video frame."""
    from spatial_tools import available_work_area
    area=available_work_area(parent.winfo_toplevel())
    left,top,right,bottom=area; work_w,work_h=right-left,bottom-top
    scale=max(1.,float(window.tk.call('tk','scaling'))/1.333)
    max_w=max(1,work_w-32); max_h=max(1,work_h-round(72*scale))
    labels=tuple(header_labels)+tuple(footer_labels)
    # Long filenames should not force a widescreen window for a portrait clip.
    for label in labels: label.configure(wraplength=max(1,min(max_w,minimum_width)-padding))
    window.update_idletasks()
    min_w=min(max_w,max(minimum_width,footer.winfo_reqwidth()+padding+8))
    def wrap(width):
        for label in labels:
            value=max(1,width-padding)
            if int(label.cget('wraplength'))!=value:label.configure(wraplength=value)
    def chrome(width):
        wrap(width); window.update_idletasks()
        # All non-preview children are packed with their requested heights.
        # Include the actual pack padding as well as the body's outer padding.
        result=padding
        for label in header_labels:
            pady=label.pack_info().get('pady',0)
            parts=window.tk.splitlist(pady) if isinstance(pady,str) else (pady if isinstance(pady,(tuple,list)) else (pady,pady))
            if len(parts)==1:parts=parts*2
            result+=label.winfo_reqheight()+sum(int(float(v)) for v in parts)
        return result+footer.winfo_reqheight()
    min_chrome=chrome(min_w)
    ratio=media_size[0]/media_size[1]
    # Start with a comfortable preview, but allow widescreen video to use more
    # room on a large monitor. Never sacrifice controls for a larger image.
    target_h=max(1,min(round(work_h*.60),max_h-min_chrome))
    width=min(max_w,max(min_w,round(target_h*ratio)+padding))
    used=chrome(width)
    w,h=fit_dimensions(width-padding,max(1,min(target_h,max_h-used)),ratio)
    width=min(max_w,max(min_w,w+padding))
    used=chrome(width)
    _,h=fit_dimensions(width-padding,max(1,min(target_h,max_h-used)),ratio)
    height=min(max_h,used+h)
    window.minsize(min_w,min(max_h,min_chrome+80)); window.maxsize(max_w,max_h)
    def resize_labels(event):
        wrap(event.width)
    body.bind('<Configure>',resize_labels,add='+')
    place_media_window(window,width,height,area,scale)


class VideoPlayer(tk.Toplevel):
    def __init__(self,parent,path,trim_callback=None,display_name=None,join_times=None):
        self.path=Path(path); self.fps,self.count,self.media_width,self.media_height=video_info(self.path)
        self.duration=self.count/self.fps
        self.cap=cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():
            self.cap.release(); raise ValueError('Cannot open recording.')
        super().__init__(parent)
        name=display_name or self.path.name
        self.title(('Trim — ' if trim_callback else 'Watch — ')+name)
        self.withdraw()
        self.configure(bg=BG)
        self.transient(parent.winfo_toplevel())
        self.audio=AudioPlayback(); self.playing=False; self.job=None; self.index=0; self.dragging=False; self.frame=None; self.photo=None
        self.position=tk.DoubleVar(value=0); self.clock=tk.StringVar(); self.next_tick=0; self.drain_deadline=None; self.play_epoch=0.; self.play_origin=0.; self.fallback_epoch=None
        self.has_sound=has_audio(self.path); self.audio_status=tk.StringVar(value='Audio track present' if self.has_sound else 'No audio track in this recording')
        body=ttk.Frame(self,padding=12); body.pack(fill='both',expand=True)
        self.name_label=ttk.Label(body,text=name,wraplength=460 if trim_callback else 700); self.name_label.pack(anchor='w',fill='x',pady=(0,6))
        # Reserve every playback/edit control before letting the video expand.
        footer=ttk.Frame(body); footer.pack(side='bottom',fill='x')
        self.canvas=aspect_canvas(body,self.media_width,self.media_height)
        self.image=self.canvas.create_image(0,0,anchor='center'); self.canvas.bind('<Configure>',lambda e:self.render())
        if join_times is not None:
            self.slider=MergeSeekBar(footer,self.position,self.duration,join_times,self.scrub_preview,self.begin_scrub,self.end_scrub,self.fps)
            self.slider.pack(fill='x',pady=(8,0))
            ttk.Label(footer,text='Red lines = clip joins',foreground='#ff5555').pack(anchor='w')
        else:
            self.slider=ttk.Scale(footer,from_=0,to=self.duration,variable=self.position,command=self.scrub_preview); self.slider.pack(fill='x',pady=(8,0))
            self.slider.bind('<ButtonPress-1>',self.begin_scrub); self.slider.bind('<ButtonRelease-1>',self.end_scrub)
        row=ttk.Frame(footer); row.pack(fill='x',pady=(5,0))
        self.play_button=ttk.Button(row,text='Play',command=self.toggle); self.play_button.pack(side='left')
        ttk.Button(row,text='Restart',command=lambda:self.seek(0)).pack(side='left',padx=6)
        ttk.Label(row,textvariable=self.clock).pack(side='left',padx=8)
        ttk.Button(row,text='Close',command=self.close).pack(side='right')
        self.audio_label=ttk.Label(footer,textvariable=self.audio_status,wraplength=460 if trim_callback else 700); self.audio_label.pack(anchor='w',pady=(4,0))
        if trim_callback:
            trim=ttk.Frame(footer); trim.pack(fill='x',pady=(12,0))
            trim.columnconfigure(2,weight=1)
            self.start=tk.StringVar(value='0'); self.end=tk.StringVar(value=f'{self.duration:.6f}')
            for j,(label,var) in enumerate([('Start (seconds)',self.start),('End (seconds)',self.end)]):
                ttk.Label(trim,text=label).grid(row=j,column=0,sticky='w'); ttk.Entry(trim,textvariable=var,width=12).grid(row=j,column=1,padx=6,pady=2)
                ttk.Button(trim,text='Use current position',command=lambda v=var:v.set(f'{self.position.get():.6f}')).grid(row=j,column=2,sticky='w')
            def export():
                try:
                    start,end=float(self.start.get()),float(self.end.get())
                    if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end<=self.duration+0.001 and end-start>=1/self.fps-0.0001): raise ValueError('Choose a valid start and end, at least one frame apart.')
                except ValueError as exc: messagebox.showerror('Trim',str(exc),parent=self); return
                self.close(); trim_callback(start,end)
            ttk.Button(trim,text='Save trimmed copy',command=export).grid(row=2,column=0,columnspan=3,sticky='ew',pady=5)
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.bind('<Destroy>',self.on_destroy,add='+')
        self.show_time(0)
        fit_video_dialog(self,parent,body,footer,(self.name_label,), (self.audio_label,), (self.media_width,self.media_height),padding=24,minimum_width=480 if trim_callback else 420)
        self.seek(0)
        if not trim_callback: self.toggle()

    def render(self):
        if self.frame is None: return
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(w,h)<2: return
        self.photo=tk.PhotoImage(data=image_data(self.frame,w,h),format='PPM',master=self)
        self.canvas.coords(self.image,w/2,h/2); self.canvas.itemconfigure(self.image,image=self.photo)

    def show_time(self,seconds):
        self.clock.set(f'{seconds:.2f} / {self.duration:.2f} seconds')

    def scrub_preview(self,value):
        # The scale command fires for clicks, drags and keyboard changes.
        # Do not rewrite the thumb's value during a drag; frame timestamps
        # are discrete, but the pointer should be free to move continuously.
        seconds=float(value)
        self.seek(seconds, update_position=False)
        if self.dragging or seconds>=self.duration-0.000001:
            self.show_time(min(self.duration,max(0,seconds)))

    def begin_scrub(self,event):
        self.resume=self.playing; self.pause(); self.dragging=True

    def end_scrub(self,event):
        self.dragging=False; requested=self.position.get(); self.seek(requested)
        if requested>=self.duration-0.000001: self.position.set(self.duration); self.show_time(self.duration)
        if self.resume and self.index<self.count-1: self.toggle()

    def seek(self,seconds,update_position=True):
        i=min(self.count-1,max(0,int(seconds*self.fps)))
        if self.frame is None or i!=self.index or update_position:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES,i)
            ok,frame=self.cap.read()
            if not ok: return
            self.frame=frame; self.index=i; self.render()
        if update_position: self.position.set(i/self.fps)
        self.show_time(i/self.fps)
        if self.playing:
            self.drain_deadline=None
            self.play_audio()

    def play_audio(self):
        self.play_origin=self.index/self.fps; self.play_epoch=time.monotonic(); self.fallback_epoch=None
        try:
            self.audio.video(self.path,self.index/self.fps)
            self.audio_status.set('Audio track present' if self.has_sound else 'No audio track in this recording')
        except Exception as exc:self.audio_status.set('Audio playback unavailable: '+str(exc))

    def pause(self):
        self.audio.stop(); self.playing=False; self.drain_deadline=None
        if self.job is not None:
            self.after_cancel(self.job); self.job=None
        self.play_button.configure(text='Play')

    def toggle(self):
        if self.playing: self.pause(); return
        if self.index>=self.count-1: self.seek(0)
        self.play_audio()
        self.playing=True; self.play_button.configure(text='Pause'); self.next_tick=time.monotonic()+1/self.fps
        self.job=self.after(5,self.tick)

    def tick(self):
        self.job=None
        if not self.playing: return
        try: self.audio_status.set('Audio playback unavailable: '+self.audio.errors.get_nowait())
        except queue.Empty: pass
        now=time.monotonic()
        audio_pos=self.audio.position()
        if audio_pos is None:
            elapsed=now-self.play_epoch
        elif self.audio.busy():
            elapsed=audio_pos
        else:
            # If audio ends before video (or fails), continue from the last
            # audible media position rather than jumping to the wall clock.
            if self.fallback_epoch is None:self.fallback_epoch=now-audio_pos
            elapsed=max(audio_pos,now-self.fallback_epoch)
        t=min(self.duration,self.play_origin+elapsed)
        target=min(self.count-1,max(0,int(t*self.fps+1e-7)))
        if target!=self.index:
            # Skip late video frames instead of letting video drift behind audio.
            if target>self.index and target-self.index<=8:
                ok=True
                for _ in range(target-self.index-1):
                    if not self.cap.grab():ok=False;break
                if ok:ok,frame=self.cap.read()
            else:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES,target);ok,frame=self.cap.read()
            if ok:self.index=target;self.frame=frame;self.render()
        self.position.set(t);self.show_time(t)
        if t>=self.duration-0.000001:
            if self.audio.busy():
                if self.drain_deadline is None:self.drain_deadline=now+5
                if now<self.drain_deadline:self.job=self.after(15,self.tick);return
            self.pause();return
        self.job=self.after(8,self.tick)

    def on_destroy(self,event):
        if event.widget is self:
            self.audio.stop()
            if self.job is not None:
                try: self.after_cancel(self.job)
                except tk.TclError: pass
            self.cap.release()

    def close(self):
        self.pause(); self.cap.release(); self.destroy()
