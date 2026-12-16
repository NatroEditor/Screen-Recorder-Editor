"""Capture only a selected application's process tree and mux its PCM into the video."""
import logging
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import sys
import numpy as np
import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
log = logging.getLogger('apprecorder.audio')

class ProcessTrack:
    def __init__(self, pid, path, epoch):
        self.pid = pid
        self.path = Path(path)
        self.epoch = epoch
        self.tap = None
        self.file = None
        self.lock = threading.Lock()
        self.frames = 0
        self.peak = 0.0
        self.first_offset = 0.0
        self.error = None
        self.accept = True
        self.first_arrival=None; self.last_arrival=None; self.first_signal=None; self.last_signal=None; self.max_callback_gap=0.; self.packets=0

    def start(self):
        from proctap import ProcessAudioCapture, __version__
        log.info("ProcTap %s; using ProcessAudioCapture API", __version__)
        log.info('Starting process audio PID %s; Windows build %s',self.pid,sys.getwindowsversion().build)
        self.file = self.path.open('wb')
        try:
            self.tap = ProcessAudioCapture(pid=self.pid, on_data=self.receive)
            self.tap.start()
        except Exception:
            self.close()
            raise

    def receive(self, pcm, frames):
        if not pcm:
            return
        with self.lock:
            if not self.accept or self.file is None:
                return
            try:
                # v1.1.1 returns standardized stereo float32 at 48 kHz.
                # Its worker passes -1 for frame count; infer it from bytes.
                if len(pcm) % 8:
                    raise ValueError(f'Unexpected stereo float32 PCM byte count: {len(pcm)}')
                frames = len(pcm) // 8
                samples = np.frombuffer(pcm, dtype='<f4')
                samples = np.nan_to_num(samples, nan=0., posinf=1., neginf=-1.)
                arrival=time.monotonic()-self.epoch
                if self.last_arrival is not None:self.max_callback_gap=max(self.max_callback_gap,arrival-self.last_arrival)
                self.last_arrival=arrival; self.packets+=1
                if not self.frames:
                    self.first_arrival=arrival
                    self.first_offset = max(0., arrival-frames/48000.)
                audible=np.flatnonzero(np.max(np.abs(samples.reshape(-1,2)),axis=1)>0.001)
                if audible.size:
                    if self.first_signal is None:self.first_signal=(self.frames+int(audible[0]))/48000.
                    self.last_signal=(self.frames+int(audible[-1]))/48000.
                self.peak = max(self.peak, float(np.max(np.abs(samples))))
                self.file.write((np.clip(samples,-1.,1.)*32767).astype('<i2').tobytes())
                self.frames += frames
                if self.frames == frames: log.info("PID %s: first audio packet, %s frames", self.pid, frames)
            except Exception as exc:
                self.error = str(exc)
                log.exception('PID %s callback failed', self.pid)

    def coverage(self):
        """End of received samples relative to video start (not padded duration)."""
        with self.lock:
            return self.first_offset-getattr(self,'video_lead',0.)+self.frames/48000. if self.frames else 0.

    def finish(self, duration, timeout=1.5):
        # ProcTap delivers asynchronously; allow outstanding samples to arrive.
        # The mux trims to the video end, so no extra audible tail is exported.
        deadline=time.monotonic()+timeout
        if self.tap is not None and self.file is not None:
            while self.coverage()<duration-0.005 and time.monotonic()<deadline and not self.error:
                time.sleep(.02)
        self.close()
        log.info('PID %s: received audio end %.3fs; video end %.3fs',self.pid,self.coverage(),duration)
        log.info('SYNC audio PID=%s packets=%s first_callback=%s last_callback=%s max_callback_gap=%.3fs first_signal=%s last_signal=%s alignment_offset=%.3fs raw_audio_duration=%.3fs',self.pid,self.packets,self.first_arrival,self.last_arrival,self.max_callback_gap,self.first_signal,self.last_signal,self.first_offset-getattr(self,'video_lead',0.),self.frames/48000.)
        if self.first_arrival is not None and self.last_arrival is not None:
            span=self.last_arrival-self.first_arrival
            log.info('SYNC audio callback span=%.3fs, PCM duration=%.3fs (callback timing includes buffering)',span,self.frames/48000.)

    def close(self):
        with self.lock: self.accept = False
        if self.tap is not None:
            try: self.tap.close()
            except Exception as exc: self.error = self.error or str(exc)
            self.tap = None
        with self.lock:
            if self.file is not None:
                self.file.close(); self.file = None
        log.info('PID %s: frames=%s peak=%.6f offset=%.3f error=%s', self.pid, self.frames, self.peak, self.first_offset, self.error)


def mux_process_audio(video, track, duration):
    """Keep original video untouched unless the audio mux has succeeded."""
    video = Path(video)
    if track.frames == 0:
        raise RuntimeError(track.error or 'No audio samples received from selected application.')
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Invalid video duration')
    output = video.with_name(video.stem+'.audio.part.mp4')
    offset = track.first_offset-getattr(track,'video_lead',0.)
    if offset >= 0:
        align = f'adelay={round(offset*48000)}S:all=1'
    else:
        align = f'atrim=start_sample={round(-offset*48000)},asetpts=PTS-STARTPTS'
    graph = f'{align},apad,atrim=duration={duration:.9f}' 
    try:
        result = subprocess.run([FF,'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(video),'-f','s16le','-ar','48000','-ac','2','-i',str(track.path),'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',graph,'-c:a','aac','-b:a','192k','-t',str(duration),'-movflags','+faststart',str(output)],capture_output=True,creationflags=FLAGS)
        if result.returncode or not output.is_file():
            raise RuntimeError(result.stderr.decode(errors='replace').strip() or 'Could not combine audio and video')
        from audio_tools import has_audio
        if not has_audio(output): raise RuntimeError('Exported MP4 is missing an audio track.')
        os.replace(output,video)
    finally:
        output.unlink(missing_ok=True)
    if track.peak < 0.0001:
        return 'Audio track is silent. Check that the selected app is playing sound.'
    gap=max(0.,duration-track.coverage())
    head=max(0.,offset)
    if head>0.15:log.warning('SYNC inserted leading silence %.3fs (estimated first callback offset)',head)
    if gap>0.15:return f'Audio captured; final {gap:.2f}s missing from capture and padded with silence. See audio diagnostic.'
    return 'Audio captured from selected application.'
