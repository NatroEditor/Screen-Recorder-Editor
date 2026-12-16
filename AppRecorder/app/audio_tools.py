"""Audio stream detection, overlay mixing, and local audio preview."""
import functools, os, re, subprocess, threading, logging, queue, time
from pathlib import Path
import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

@functools.lru_cache(maxsize=256)
def _has_audio(path, size, stamp):
    p = subprocess.run([FF,'-hide_banner','-i',path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=FLAGS)
    return bool(re.search(r'Stream #\d+:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Audio:',p.stderr.decode(errors='replace')))

def has_audio(path):
    p=Path(path); s=p.stat()
    return _has_audio(str(p),s.st_size,s.st_mtime_ns)

def overlay_audio_graph(bg,fg,start,length,duration,mode):
    """Return a filtergraph and output pad, or no audio if selected inputs are silent."""
    if mode not in ('Background','Overlay','Both'): raise ValueError('Invalid audio source.')
    parts=[]; labels=[]
    for i,path in enumerate((bg,fg)):
        if mode not in ('Both',('Background','Overlay')[i]) or not has_audio(path): continue
        label=f'a{i}'; labels.append(label)
        chain=f'[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS'
        if i==1: chain+=f',atrim=duration={length:.9f},adelay={round(start*48000)}S:all=1'
        parts.append(chain+f',apad,atrim=duration={duration:.9f}[{label}]')
    if not labels:return '',None
    if len(labels)==2: parts.append('[a0][a1]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95:latency=1[aout]'); return ';'.join(parts),'[aout]'
    return ';'.join(parts),'['+labels[0]+']'

class PlaybackClock:
    """Media time at the audio device, not at the decoder or UI timer."""
    def __init__(self):
        self.anchors=(); self.end=0.; self.started=False
    def submit(self, dac, frames):
        # Each anchor describes when these actual media samples reach the DAC.
        start=self.end; self.end+=frames/48000.
        self.anchors=(*self.anchors[-63:], (dac,start,self.end))
        self.started=True
    def position(self, now=None):
        now=time.monotonic() if now is None else now
        for dac,start,end in reversed(self.anchors):
            if now>=dac: return min(end,start+now-dac)
        return 0.

class AudioPlayback:
    """Buffered decoder and DAC-timestamped audio playback."""
    def __init__(self):self.session=None; self.errors=queue.Queue()
    def busy(self):
        return self.session is not None and not self.session[2].is_set()
    def position(self):
        """Seconds since requested seek. None means no audio session."""
        return None if self.session is None else self.session[3].position()
    def stop(self):
        s=self.session;self.session=None
        if s:
            s[0].set()
            p=s[1]
            if p.poll() is None:
                try:p.kill()
                except OSError:pass
    def start(self,args):
        self.stop()
        while True:
            try:self.errors.get_nowait()
            except queue.Empty:break
        import sounddevice as sd
        p=subprocess.Popen([FF,'-hide_banner','-loglevel','error','-nostdin',*args,'-vn','-ac','2','-ar','48000','-f','s16le','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=FLAGS)
        stop=threading.Event();done=threading.Event();clock=PlaybackClock();self.session=(stop,p,done,clock)
        def run():
            stream=None; finished=threading.Event(); eof=threading.Event()
            buffers=queue.Queue(maxsize=48); carry=b''; underruns=0
            def read_chunk():
                chunk=p.stdout.read(3840)
                return chunk[:len(chunk)//4*4]
            def callback(outdata,frames,ts,status):
                nonlocal carry,underruns
                if stop.is_set():raise sd.CallbackAbort
                view=memoryview(outdata).cast('B'); view[:]=bytes(len(view)); written=0
                while written<len(view):
                    if not carry:
                        try:carry=buffers.get_nowait()
                        except queue.Empty:break
                    n=min(len(carry),len(view)-written)
                    view[written:written+n]=carry[:n];carry=carry[n:];written+=n
                if written:
                    dac=time.monotonic()+max(0.,ts.outputBufferDacTime-ts.currentTime)
                    clock.submit(dac,written//4)
                if status.output_underflow or (written<len(view) and not eof.is_set()):underruns+=1
                if eof.is_set() and buffers.empty() and not carry:raise sd.CallbackStop
            try:
                # Buffer ~120 ms before starting output, so startup latency does
                # not cause the picture to start before the first sound sample.
                for _ in range(6):
                    chunk=read_chunk()
                    if not chunk:eof.set();break
                    buffers.put(chunk)
                if buffers.empty():
                    if not stop.is_set():raise RuntimeError('No decodable audio samples.')
                    return
                if stop.is_set():return
                stream=sd.RawOutputStream(samplerate=48000,channels=2,dtype='int16',blocksize=960,callback=callback,finished_callback=finished.set)
                stream.start()
                while not stop.is_set() and not eof.is_set():
                    chunk=read_chunk()
                    if not chunk:eof.set();break
                    while not stop.is_set() and not finished.is_set():
                        try:buffers.put(chunk,timeout=.05);break
                        except queue.Full:pass
                    if finished.is_set():break
                while not stop.is_set() and not finished.wait(.03):
                    if not stream.active:break
                if stop.is_set():stream.abort()
                if underruns:logging.warning('Preview audio underruns: %s',underruns)
            except Exception as exc:
                if not stop.is_set():
                    logging.exception('Audio playback failed');self.errors.put(str(exc))
            finally:
                try:
                    if stream is not None:stream.close()
                    if p.poll() is None:p.kill()
                    p.stdout.close();p.wait()
                finally:done.set()
        threading.Thread(target=run,daemon=True).start()
    def video(self,path,seconds):
        self.stop()
        if has_audio(path):self.start(['-ss',str(seconds),'-i',str(path),'-map','0:a:0'])
    def overlay(self,bg,fg,start,length,duration,mode):
        self.stop()
        graph,out=overlay_audio_graph(bg,fg,start,length,duration,mode)
        if out:self.start(['-i',str(bg),'-i',str(fg),'-filter_complex',graph,'-map',out,'-t',str(duration)])
