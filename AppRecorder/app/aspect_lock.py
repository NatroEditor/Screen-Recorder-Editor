"""Optional proportion constraints for media rectangles."""
import math


def _even(value):
    return 2 * round(value / 2)


def proportional_size(wanted, ratio, max_w, max_h):
    """Largest requested even-pixel size within bounds, with rounding only."""
    max_w, max_h = int(max_w)//2*2, int(max_h)//2*2
    if min(max_w,max_h)<2: return 0,0
    ratio=max(1e-9,float(ratio))
    w=min(max_w,max_h*ratio,max(2.,wanted))
    h=w/ratio
    return min(max_w,max(2,_even(w))),min(max_h,max(2,_even(h)))


def draw_locked(start, end, ratio, width, height):
    width,height=width//2*2,height//2*2
    x,y=(_even(v) for v in start)
    x,y=min(width,max(0,x)),min(height,max(0,y))
    dx,dy=end[0]-start[0],end[1]-start[1]
    if not dx and not dy:return x,y,0,0
    sx=-1 if dx<0 else 1; sy=-1 if dy<0 else 1
    max_w=x if sx<0 else width-x; max_h=y if sy<0 else height-y
    # Choose the dominant displacement in aspect-normalized units.
    w,h=proportional_size(max(abs(dx),abs(dy)*ratio),ratio,max_w,max_h)
    return x-w if sx<0 else x,y-h if sy<0 else y,w,h


def resize_locked(rect,mode,dx,dy,width,height,ratio):
    """Anchor opposite edge/corner; center the perpendicular side for edge handles."""
    x,y,w,h=rect
    width,height=width//2*2,height//2*2
    if mode=='move':
        return max(0,min(width-w,x+_even(dx))),max(0,min(height-h,y+_even(dy))),w,h
    hor= 'w' if 'w' in mode else 'e' if 'e' in mode else None
    ver= 'n' if 'n' in mode else 's' if 's' in mode else None
    if not (hor or ver):return rect
    dw=(-dx if hor=='w' else dx) if hor else 0
    dh=(-dy if ver=='n' else dy) if ver else 0
    delta=dw if hor and (not ver or abs(dw)>=abs(dh*ratio)) else dh*ratio
    # A perpendicular arrow on an edge handle should not move the edge.
    if not delta:return rect
    cx,cy=x+w/2,y+h/2
    ax=x+w if hor=='w' else x if hor=='e' else cx
    ay=y+h if ver=='n' else y if ver=='s' else cy
    max_w=ax if hor=='w' else width-ax if hor=='e' else 2*min(cx,width-cx)
    max_h=ay if ver=='n' else height-ay if ver=='s' else 2*min(cy,height-cy)
    nw,nh=proportional_size(w+delta,ratio,max_w,max_h)
    if min(nw,nh)<2:return rect
    nx=ax-nw if hor=='w' else ax if hor=='e' else _even(cx-nw/2)
    ny=ay-nh if ver=='n' else ay if ver=='s' else _even(cy-nh/2)
    return int(max(0,min(width-nw,nx))),int(max(0,min(height-nh,ny))),nw,nh
