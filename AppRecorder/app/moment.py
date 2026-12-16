"""Optional final clip limit, applied after video timing repair and audio mux."""
import math
import os
import subprocess
import uuid
from pathlib import Path

DEFAULT_SECONDS = 30
MAX_SECONDS = 86400


def valid_seconds(value):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError('Choose a whole number of seconds from 1 to 86400.') from None
    if not math.isfinite(n) or not n.is_integer() or not 1 <= n <= MAX_SECONDS:
        raise ValueError('Choose a whole number of seconds from 1 to 86400.')
    return int(n)


def moment_seconds(settings):
    try:
        return valid_seconds(settings.get('moment_seconds', DEFAULT_SECONDS))
    except ValueError:
        return DEFAULT_SECONDS


def limit_recording(path, seconds):
    """Keep last N seconds, preserving A/V alignment. No-op for shorter files.

    Replace the original only after checking the completed temporary export.
    If export fails the original full recording remains available.
    """
    from video_tools import video_info
    from audio_tools import FF, FLAGS, has_audio
    seconds = valid_seconds(seconds)
    path = Path(path)
    fps, frames, _, _ = video_info(path)
    keep = max(1, math.floor(seconds * fps + 1e-7))
    if frames <= keep:
        return False
    start = (frames - keep) / fps
    duration = keep / fps
    audio = has_audio(path)
    temp = path.with_name('.apprecorder-' + uuid.uuid4().hex + '.part.mp4')
    # Accurate input seek with transcoding; reset both tracks to clip start.
    cmd = [FF, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
           '-ss', f'{start:.12f}', '-i', str(path), '-map', '0:v:0',
           '-frames:v', str(keep), '-c:v', 'libx264', '-preset', 'veryfast',
           '-crf', '18', '-pix_fmt', 'yuv420p']
    if audio:
        cmd += ['-map', '0:a:0', '-af', f'apad,atrim=duration={duration:.12f}',
                '-c:a', 'aac', '-b:a', '192k']
    else:
        cmd += ['-an']
    cmd += ['-t', f'{duration:.12f}', '-movflags', '+faststart', str(temp)]
    try:
        result = subprocess.run(cmd, capture_output=True, creationflags=FLAGS)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace').strip()[-2000:])
        actual_fps, actual_count, _, _ = video_info(temp)
        if actual_count != keep or abs(actual_fps-fps) > .01 or has_audio(temp) != audio:
            raise RuntimeError('Moment duration or audio verification failed.')
        os.replace(temp, path)
        return True
    finally:
        temp.unlink(missing_ok=True)
