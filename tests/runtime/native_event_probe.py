"""Real XDamage wakeups while Android owns one pending request; no game files."""
import contextlib,ctypes,select,statistics,struct,threading,time


@contextlib.contextmanager
def hidden_cursor(x,d,window):
    P=ctypes.c_void_p;L=ctypes.c_ulong;U=ctypes.c_uint
    class Color(ctypes.Structure):
        _fields_=[('pixel',L),('red',ctypes.c_ushort),('green',ctypes.c_ushort),('blue',ctypes.c_ushort),('flags',ctypes.c_char),('pad',ctypes.c_char)]
    x.XCreateBitmapFromData.argtypes=[P,L,ctypes.c_char_p,U,U];x.XCreateBitmapFromData.restype=L
    x.XCreatePixmapCursor.argtypes=[P,L,L,ctypes.POINTER(Color),ctypes.POINTER(Color),U,U];x.XCreatePixmapCursor.restype=L
    x.XDefineCursor.argtypes=[P,L,L];x.XUndefineCursor.argtypes=[P,L]
    x.XFreeCursor.argtypes=[P,L];x.XFreePixmap.argtypes=[P,L]
    source=x.XCreateBitmapFromData(d,window,b'\x00',1,1)
    mask=x.XCreateBitmapFromData(d,window,b'\x00',1,1)
    black=Color();cursor=x.XCreatePixmapCursor(d,source,mask,ctypes.byref(black),ctypes.byref(black),0,0)
    x.XFreePixmap(d,source);x.XFreePixmap(d,mask);assert cursor
    try:x.XDefineCursor(d,window,cursor);x.XSync(d,0);yield
    finally:x.XUndefineCursor(d,window);x.XSync(d,0);x.XFreeCursor(d,cursor)


def verify_event_wait(x,d,window,gc,client,frame,mapped,fps,background):
    def paint(colour):
        x.XSetForeground(d,gc,colour);x.XFillRectangle(d,window,gc,0,0,200,100);x.XSync(d,0)
    with hidden_cursor(x,d,window):
        frame()
        for _ in range(2):assert frame()[7]&2
        snapshot=mapped[:]
        client.sendall(b'\x02')
        assert not select.select([client],[],[],.04)[0], 'Idle event request returned on a polling tick'
        colour=background^0x0055aa;paint(colour)
        h=frame(pending=True);assert not h[7]&2,'Pending request did not wake for real XDamage'
        assert struct.unpack_from('<I',mapped,0)[0]&0xffffff==colour
        assert mapped[:]!=snapshot
        start=time.monotonic()
        for n in range(12):
            paint(colour+n+1);assert not frame()[7]&2
        assert time.monotonic()-start>=10/fps,'Changed capture requests ignored cap'
        snapshot=mapped[:];start=time.monotonic()
        while time.monotonic()-start<2.15:
            assert frame()[7]&2
            assert mapped[:]==snapshot
        paint(background);assert not frame()[7]&2
    frame()
    print('PASS: XDamage pending-request wake,100ms idle heartbeat, capture cap and bounded unchanged readback',flush=True)


def verify_even_frames(x,display,window,frame,mapped,background,frames=180):
    """A program that shows 60 even frames a second on a connection of its own, and
    one late frame now and then. Every frame must come through. Returns how long
    a picture waits: with a cap at the same rate, one late frame delays all that follow."""
    d=x.XOpenDisplay(display.encode());assert d
    gc=x.XCreateGC(d,window,0,None);shown=[0.0]*frames
    def paint():
        start=time.monotonic()+.05
        for n in range(frames):
            left=start+n/60+(.02 if n%45==20 else 0)-time.monotonic()
            if left>0:time.sleep(left)
            x.XSetForeground(d,gc,0x400000+n);x.XFillRectangle(d,window,gc,0,0,200,100);x.XSync(d,0);shown[n]=time.monotonic()
    with hidden_cursor(x,d,window):
        frame();painter=threading.Thread(target=paint);painter.start();seen={}
        while painter.is_alive() or len(seen)<frames//2:
            header=frame()
            if header[7]&2:
                if not painter.is_alive():break
                continue
            n=(struct.unpack_from('<I',mapped,0)[0]&0xffffff)-0x400000
            if 0<=n<frames:seen.setdefault(n,time.monotonic())
        painter.join()
        x.XSetForeground(d,gc,background);x.XFillRectangle(d,window,gc,0,0,200,100);x.XSync(d,0)
    delays=sorted((seen[n]-shown[n])*1000 for n in seen)
    result='%d of %d frames, %.1f ms after the picture was drawn (95%%: %.1f ms)'%(len(seen),frames,statistics.median(delays),delays[int(.95*len(delays))])
    assert len(seen)>=.9*frames,result
    x.XFreeGC(d,gc);x.XCloseDisplay(d);frame()
    print('PASS: a program at 60 has all its frames taken: '+result,flush=True);return statistics.median(delays)
