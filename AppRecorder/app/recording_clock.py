"""Preserve elapsed recording time even when the capture encoder misses slots."""
import logging
import math
import os
from pathlib import Path
import cv2


def frame_slot(elapsed, fps):
    return max(0, math.floor(max(0., elapsed)*fps + 1e-9))


def output_count(elapsed, fps, slots):
    if not slots:
        return 0
    return max(slots[-1]+1, round(max(0.,elapsed)*fps), 1)


def repeat_counts(slots, total):
    """Each sample stays visible until the next sample's real-time slot."""
    if not slots or slots[0]!=0 or any(a>=b for a,b in zip(slots,slots[1:])) or total<=slots[-1]:
        raise ValueError('Invalid recording timeline')
    return [b-a for a,b in zip(slots, [*slots[1:], total])]


def restore_elapsed_video(path, fps, slots, total):
    """Fill missed frame slots after recording; don't accelerate footage to catch up.

    The normal no-drop path requires no additional encoding. If the encoder
    could not sustain the requested rate, hold the last captured picture in
    missing slots. Keep CFR for compatibility with the existing editor.
    """
    counts=repeat_counts(slots,total)
    if all(n==1 for n in counts):
        return False
    path=Path(path)
    temp=path.with_name(path.stem+'.timing.part.mp4')
    cap=cv2.VideoCapture(str(path)); writer=None
    try:
        if not cap.isOpened():raise RuntimeError('Cannot open temporary recording for timing repair.')
        w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        writer=cv2.VideoWriter(str(temp),cv2.VideoWriter_fourcc(*'mp4v'),float(fps),(w,h))
        if not writer.isOpened():raise RuntimeError('Cannot open timing repair encoder.')
        for n in counts:
            ok,frame=cap.read()
            if not ok:raise RuntimeError('Missing encoded source frame during timing repair.')
            for _ in range(n):writer.write(frame)
        writer.release();writer=None;cap.release()
        verify=cv2.VideoCapture(str(temp))
        try:
            actual=int(verify.get(cv2.CAP_PROP_FRAME_COUNT)); rate=verify.get(cv2.CAP_PROP_FPS)
            if not verify.isOpened() or actual!=total or abs(rate-fps)>.01:
                raise RuntimeError(f'Timing repair verification failed: {actual} frames at {rate} FPS.')
        finally:verify.release()
        os.replace(temp,path)
        logging.info('SYNC repaired frame slots: source=%s output=%s fps=%s duration=%.3fs',len(slots),total,fps,total/fps)
        return True
    finally:
        if writer is not None:writer.release()
        cap.release();temp.unlink(missing_ok=True)
