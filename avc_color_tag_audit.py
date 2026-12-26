"""Audit color tags in a local single-track AVC MP4 at two independent layers."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys

LIMIT = 32 * 1024 * 1024
PROFILES = {
    "bt709": ((1,1,1), ("bt709","bt709","bt709")),
    "bt2020-pq": ((9,16,9), ("bt2020","smpte2084","bt2020nc")),
    "bt2020-hlg": ((9,18,9), ("bt2020","arib-std-b67","bt2020nc")),
}

def boxes(buf, start, end):
    while start < end:
        if end-start < 8:
            raise ValueError("truncated MP4 box")
        size, name = struct.unpack_from(">I4s", buf, start)
        header = 8
        if size == 1:
            if end-start < 16:
                raise ValueError("truncated extended MP4 size")
            size = struct.unpack_from(">Q",buf,start+8)[0]
            header = 16
        elif size == 0:
            size = end-start
        if size < header or size > end-start:
            raise ValueError("invalid MP4 box size")
        yield name, start+header, start+size
        start += size

def one(buf, span, name):
    found = [(a,b) for n,a,b in boxes(buf,*span) if n==name]
    if len(found)!=1:
        raise ValueError("expected one " + name.decode("ascii") + " box")
    return found[0]

def get_nclx(buf):
    root = (0,len(buf))
    one(buf,root,b"ftyp")
    moov = one(buf,root,b"moov")
    tracks = []
    for tag,a,b in boxes(buf,*moov):
        if tag != b"trak":
            continue
        mdia = one(buf,(a,b),b"mdia")
        h,i = one(buf,mdia,b"hdlr")
        if i-h < 12:
            raise ValueError("truncated MP4 handler")
        if buf[h+8:h+12] == b"vide":
            tracks.append(mdia)
    if len(tracks)!=1:
        raise ValueError("expected exactly one video track")
    stsd = one(buf,one(buf,one(buf,tracks[0],b"minf"),b"stbl"),b"stsd")
    a,b=stsd
    if b-a < 8 or buf[a:a+4] != b"\0"*4 or struct.unpack_from(">I",buf,a+4)[0]!=1:
        raise ValueError("expected one MP4 sample description")
    entries=list(boxes(buf,a+8,b))
    if len(entries)!=1 or entries[0][0] not in (b"avc1",b"avc3"):
        raise ValueError("expected an AVC avc1 or avc3 video sample entry")
    _,a,b=entries[0]
    if b-a < 78:
        raise ValueError("truncated AVC visual sample entry")
    colors=[(x,y) for n,x,y in boxes(buf,a+78,b) if n==b"colr"]
    if not colors:
        return None
    if len(colors)!=1:
        raise ValueError("multiple color descriptions are outside scope")
    a,b=colors[0]
    if b-a != 11 or buf[a:a+4] != b"nclx":
        raise ValueError("only MP4 nclx color descriptions are supported")
    prime,transfer,matrix,bits=struct.unpack_from(">HHHB",buf,a+4)
    if bits & 127:
        raise ValueError("nonzero nclx reserved bits")
    return [prime,transfer,matrix,bool(bits&128)]

def invoke(command, data=None):
    r=subprocess.run(command,input=data,capture_output=True,timeout=30)
    if r.returncode:
        raise ValueError(command[0]+" could not read the supported video stream")
    return r.stdout

def inspect(path, profile, range_name):
    if not path.is_file():
        raise ValueError("expected a local regular MP4 file")
    with path.open("rb") as f:
        buf=f.read(LIMIT+1)
    if len(buf)>LIMIT:
        raise ValueError("MP4 exceeds the 32 MiB quick-check limit")
    observed_container=get_nclx(buf)
    # No re-encoding: probing the raw H.264 removes the MP4 color description.
    elementary=invoke(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe",
                       "-f","mov","-enable_drefs","0","-i",str(path.absolute()),"-map","0:v:0",
                       "-c","copy","-bsf:v","h264_mp4toannexb","-f","h264","pipe:1"])
    if not elementary:
        raise ValueError("no AVC data was extracted")
    result=json.loads(invoke(["ffprobe","-v","error","-protocol_whitelist","pipe",
                  "-f","h264","-i","pipe:0","-show_entries",
                  "stream=color_primaries,color_transfer,color_space,color_range","-of","json"],elementary))
    streams=result.get("streams",[])
    if len(streams)!=1:
        raise ValueError("could not identify one elementary AVC stream")
    nclx_want, raw_want=PROFILES[profile]
    expected_container=[*nclx_want,range_name=="full"]
    expected_stream=[*raw_want,"pc" if range_name=="full" else "tv"]
    observed_stream=[streams[0].get(k) for k in ("color_primaries","color_transfer","color_space","color_range")]
    cs=observed_container==expected_container
    ss=observed_stream==expected_stream
    return {"pass":cs and ss,"profile":profile,"range":range_name,
            "order":["primaries","transfer","matrix","range"],
            "container_nclx":{"observed":observed_container,"expected":expected_container,"pass":cs},
            "avc_stream":{"observed":observed_stream,"expected":expected_stream,"pass":ss}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--profile",choices=PROFILES,required=True)
    p.add_argument("--range",choices=("limited","full"),required=True)
    a=p.parse_args()
    try:
        r=inspect(a.input,a.profile,a.range)
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print(f"Invalid or unsupported input: {exc}",file=sys.stderr)
        return 2
    print(json.dumps(r,indent=2))
    return 0 if r["pass"] else 1

if __name__=="__main__":
    raise SystemExit(main())
