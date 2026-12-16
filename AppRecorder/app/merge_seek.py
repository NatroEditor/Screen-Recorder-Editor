"""Playback seek bar with red markers for the joins in a merged preview."""
import math
import tkinter as tk
from jump_scroll import DragGate


def merge_join_times(durations, fps, audio):
    """Predict concat join times using its normalized video and audio lengths.

    CFR video is rounded to the first clip's frame rate; concat uses the
    longer of each segment's video and padded/trimmed audio streams.
    """
    elapsed = 0.0
    joins = []
    for duration in durations[:-1]:
        video_length = max(1, math.floor(duration * fps + 0.5)) / fps
        elapsed += max(video_length, round(duration * 48000) / 48000) if audio else video_length
        # The preview is encoded on the output frame grid.
        joins.append(math.floor(elapsed * fps + 0.5) / fps)
    return tuple(joins)


class MergeSeekBar(tk.Canvas):
    """A marked track that retains click-to-seek, drag and arrow keys."""
    def __init__(self, parent, variable, duration, joins, command, begin, end, fps):
        super().__init__(parent, height=20, bg='#111827', highlightthickness=0, takefocus=True, cursor='hand2')
        self.variable, self.duration = variable, duration
        self.joins = tuple(t for t in joins if math.isfinite(t) and 0 < t < duration)
        self.command, self.begin, self.end, self.fps = command, begin, end, fps
        self.drag_gate = DragGate()
        self.trace = variable.trace_add('write', self.redraw)
        self.bind('<Configure>', self.redraw)
        self.bind('<FocusIn>', self.redraw)
        self.bind('<FocusOut>', self.redraw)
        self.bind('<ButtonPress-1>', self.press)
        self.bind('<B1-Motion>', self.drag)
        self.bind('<ButtonRelease-1>', self.release)
        self.bind('<Left>', lambda e: self.key(-1))
        self.bind('<Right>', lambda e: self.key(1))
        self.bind('<Home>', lambda e: self.key(absolute=0))
        self.bind('<End>', lambda e: self.key(absolute=self.duration))
        self.bind('<Destroy>', self.cleanup, add='+')

    def limits(self):
        return 8, max(9, self.winfo_width()-9)

    def x_at(self, seconds):
        left, right = self.limits()
        return left + (right-left)*max(0, min(1, seconds/self.duration))

    def redraw(self, *_):
        self.delete('all')
        left, right = self.limits()
        x = self.x_at(self.variable.get())
        self.create_rectangle(left, 5, right, 15, fill='#c5c6c8', outline='#797d85')
        self.create_rectangle(x-6, 3, x+6, 17, fill='#eeeff1', outline='#656b74', tags='thumb')
        for t in self.joins:
            px = self.x_at(t)
            self.create_line(px, 1, px, 19, fill='#ff3434', width=2, tags='join')
        if self.focus_get() is self:
            self.create_rectangle(0, 0, self.winfo_width()-1, 19, outline='#93b4d8', dash=(2,2))

    def set_at(self, x):
        left, right = self.limits()
        self.set_value(self.duration*max(0, min(1, (x-left)/(right-left))))

    def set_value(self, value):
        self.variable.set(value)
        self.command(str(value))

    def press(self, event):
        self.focus_set()
        self.drag_gate.press(event)
        self.begin(event)
        self.set_at(event.x)
        return 'break'

    def drag(self, event):
        if self.drag_gate.ready(event): self.set_at(event.x)
        return 'break'

    def release(self, event):
        if self.drag_gate.ready(event): self.set_at(event.x)
        self.drag_gate.release()
        self.end(event)
        return 'break'

    def key(self, step=0, absolute=None):
        value = self.variable.get()+step/self.fps if absolute is None else absolute
        self.set_value(max(0, min(self.duration, value)))
        return 'break'

    def cleanup(self, event):
        if event.widget is self:
            self.variable.trace_remove('write', self.trace)
