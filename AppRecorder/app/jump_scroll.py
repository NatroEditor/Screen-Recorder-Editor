"""App-wide click-to-position with a short hold before dragging."""
import time

DRAG_DELAY = 0.1


class DragGate:
    """Ignore motion during the first 100 ms of a pointer press."""
    def __init__(self):
        self.started = None

    def press(self, event=None):
        self.started = time.monotonic() if event is None else event.time / 1000

    def ready(self, event=None):
        if self.started is None: return False
        now = time.monotonic() if event is None else event.time / 1000
        return (now - self.started) % (2**32 / 1000) >= DRAG_DELAY - 1e-9

    def release(self):
        self.started = None


def install_jump_scroll(root):
    # Click immediately, but ignore pointer movement for the first 100 ms.
    # Release never jumps to the release coordinate after a short click.
    root.tk.eval(r'''
        namespace eval ::apprecorder {variable pressed; array set pressed {}}
        proc ::apprecorder::arm {w t} {
            variable pressed
            set pressed($w) $t
        }
        proc ::apprecorder::ready {w t} {
            variable pressed
            return [expr {[info exists pressed($w)] && (($t - $pressed($w)) & 0xffffffff) >= 100 && ![$w instate disabled]}]
        }
        proc ::apprecorder::disarm {w} {
            variable pressed
            unset -nocomplain pressed($w)
        }
        proc ::apprecorder::scalePress {w x y t} {
            if {[$w instate disabled]} {return}
            ::apprecorder::arm $w $t
            ttk::scale::Jump $w $x $y
        }
        proc ::apprecorder::scaleDrag {w x y t} {
            if {[::apprecorder::ready $w $t]} {ttk::scale::Drag $w $x $y}
        }
        proc ::apprecorder::scaleRelease {w x y} {
            ::apprecorder::disarm $w
            ttk::scale::Release $w $x $y
        }
        proc ::apprecorder::scrollPress {w x y t} {
            if {[$w instate disabled]} {return}
            ::apprecorder::arm $w $t
            upvar #0 ::ttk::scrollbar::State state
            unset -nocomplain state(first)
            if {![string match *trough [$w identify $x $y]]} {
                ttk::scrollbar::Press $w $x $y
                return
            }
            lassign [$w get] first last
            set size [expr {max(0.0, min(1.0, $last - $first))}]
            set target [expr {max(0.0, min(1.0 - $size, [$w fraction $x $y] - $size/2.0))}]
            set state(xPress) $x
            set state(yPress) $y
            set state(first) $target
            ttk::scrollbar::Moveto $w $target
        }
        proc ::apprecorder::scrollDrag {w x y t} {
            if {[::apprecorder::ready $w $t]} {ttk::scrollbar::Drag $w $x $y}
        }
        proc ::apprecorder::scrollRelease {w x y} {
            ::apprecorder::disarm $w
            ttk::scrollbar::Release $w $x $y
        }
        bind TScale <Button-1> {::apprecorder::scalePress %W %x %y %t}
        bind TScale <B1-Motion> {::apprecorder::scaleDrag %W %x %y %t}
        bind TScale <ButtonRelease-1> {::apprecorder::scaleRelease %W %x %y}
        bind TScrollbar <Button-1> {::apprecorder::scrollPress %W %x %y %t}
        bind TScrollbar <B1-Motion> {::apprecorder::scrollDrag %W %x %y %t}
        bind TScrollbar <ButtonRelease-1> {::apprecorder::scrollRelease %W %x %y}
        bind TScale <Destroy> {::apprecorder::disarm %W}
        bind TScrollbar <Destroy> {::apprecorder::disarm %W}
    ''')
