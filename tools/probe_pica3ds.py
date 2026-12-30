#!/usr/bin/env python3
"""Local PicaNative offscreen dual-screen probe with original synthetic pixels.
No game or standard 3DS GPU commands are used; success checks a real renderer,
not game compatibility. Loads only a trusted locally built PicaNative library.
"""
from __future__ import annotations
import argparse
import ctypes as C
import os
from pathlib import Path
import sys
from tools.backend3ds import outside_repository, BackendError

PICA_REVISION = "c6b31963f88fdfebd15327ce8db1508b70850202"
BASE = 0x18000000
TOP_SIZE = 400*240*4
BOTTOM_SIZE = 320*240*4
STRIDE = 240*4


class Screen(C.Structure):
    _fields_ = [(name, C.c_uint32) for name in ("address", "format", "stride", "right")]


MapFn = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_uint32, C.c_uint32)


class SyntheticFrames:
    def __init__(self):
        self.buffer = (C.c_uint8 * (TOP_SIZE + BOTTOM_SIZE))()
        # Original geometric patterns; no art, game data or textures.
        for x in range(400):
            for y in range(240):
                value = 255 if (x//40+y//40)%2 else 32
                offset = (x*240+y)*4
                self.buffer[offset:offset+4] = [255, value, value, value]
        for x in range(320):
            for y in range(240):
                value = 240 if (x//20)%2 else 64
                offset = TOP_SIZE+(x*240+y)*4
                self.buffer[offset:offset+4] = [255, value, value, value]
        self.callback = MapFn(self.map)
        self.screens = (Screen*2)(Screen(BASE,0,STRIDE,0),Screen(BASE+TOP_SIZE,0,STRIDE,0))

    def map(self, _user, address, size):
        offset = int(address)-BASE
        if size<=0 or offset<0 or offset+size>len(self.buffer):
            return None
        return C.addressof(self.buffer)+offset


def validate_ppm(path: Path) -> tuple[int,int]:
    data = path.read_bytes()
    # PicaNative API promises PPM. Parse the binary P6 header, with comments.
    pos = 0
    def token():
        nonlocal pos
        while pos<len(data):
            if data[pos]==35:
                end=data.find(b"\n",pos)
                if end<0: raise ValueError("unterminated PPM comment")
                pos=end+1
            elif data[pos] in b" \t\r\n":
                pos+=1
            else:
                break
        start=pos
        while pos<len(data) and data[pos] not in b" \t\r\n":
            pos+=1
        return data[start:pos]
    if token()!=b"P6":
        raise ValueError("not binary PPM")
    width,height,depth=int(token()),int(token()),int(token())
    if (width,height)!=(400,480) or depth!=255 or pos>=len(data) or data[pos] not in b" \t\r\n":
        raise ValueError("unexpected PPM dimensions or format")
    pos+=2 if data[pos:pos+2]==b"\r\n" else 1
    pixels=data[pos:]
    if len(pixels)!=width*height*3 or not any(pixels[i:i+3]!=pixels[:3] for i in range(3,len(pixels),3)):
        raise ValueError("invalid or blank synthetic dual-screen frame")
    return width,height


def bind(lib, name, restype, *argtypes):
    function=getattr(lib,name)
    function.restype=restype
    function.argtypes=list(argtypes)
    return function


def probe(dll: Path, output: Path) -> tuple[int,int]:
    dll=dll.resolve(strict=True)
    if not dll.is_file():
        raise BackendError("PicaNative library is not a regular file")
    output=outside_repository(output,"synthetic image output")
    if output.exists() or output.suffix.lower()!=".ppm":
        raise BackendError("choose a fresh .ppm output outside the repository")
    output.parent.mkdir(parents=True,exist_ok=True)
    directory=os.add_dll_directory(str(dll.parent)) if os.name=="nt" else None
    try:
        lib=C.CDLL(str(dll))
        create=bind(lib,"pn_create",C.c_void_p,MapFn,C.c_void_p,C.POINTER(C.c_char),C.c_uint32)
        destroy=bind(lib,"pn_destroy",None,C.c_void_p)
        open_screen=bind(lib,"pn_offscreen_open",C.c_void_p,C.c_void_p,C.c_uint32)
        close_screen=bind(lib,"pn_window_close",None,C.c_void_p)
        shot=bind(lib,"pn_window_shot",C.c_int,C.c_void_p,C.POINTER(Screen),C.c_char_p)
        frame=SyntheticFrames()
        error=C.create_string_buffer(1024)
        engine=create(frame.callback,None,error,len(error))
        if not engine:
            raise BackendError("PicaNative GPU initialization failed: "+error.value.decode(errors="replace"))
        try:
            window=open_screen(engine,1)
            if not window: raise BackendError("PicaNative offscreen target failed")
            try:
                if not shot(window,frame.screens,os.fsencode(output)):
                    raise BackendError("PicaNative screen capture failed")
            finally:
                close_screen(window)
        finally:
            destroy(engine)
        return validate_ppm(output)
    finally:
        if directory is not None:
            directory.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",required=True,type=Path,help="Trusted locally built PicaNative engine")
    p.add_argument("--output",required=True,type=Path,help="New PPM file outside repository")
    args=p.parse_args(argv)
    try:
        dims=probe(args.library,args.output)
        print(f"PicaNative synthetic dual-screen capture PASS {dims[0]}x{dims[1]}; gameplay not tested")
        return 0
    except (BackendError,OSError,ValueError,AttributeError) as e:
        print(f"PicaNative probe: {e}",file=sys.stderr)
        return 1
if __name__=="__main__":
    sys.exit(main())
