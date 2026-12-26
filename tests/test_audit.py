import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
AVAILABLE=bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

def sample(profile):
    p,t,m=("bt709","bt709","bt709") if profile=="709" else ("bt2020","arib-std-b67","bt2020nc")
    args=["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=64x32:rate=8","-t","0.5",
          "-vf",f"setparams=range=limited:color_primaries={p}:color_trc={t}:colorspace={m}",
          "-c:v","libx264","-pix_fmt","yuv420p","-color_primaries",p,"-color_trc",t,
          "-colorspace",m,"-color_range","tv","-movflags",
          "frag_keyframe+empty_moov+default_base_moof+write_colr","-f","mp4","pipe:1"]
    r=subprocess.run(args,capture_output=True,timeout=20)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace"))
    return r.stdout

def patch(raw, p,t,m,full=False):
    assert raw.count(b"nclx")==1
    out=bytearray(raw)
    struct.pack_into(">HHHB",out,out.index(b"nclx")+4,p,t,m,128 if full else 0)
    return out

@unittest.skipUnless(AVAILABLE,"requires FFmpeg and ffprobe")
class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt709=sample("709")
        cls.hlg=sample("HLG")

    def invoke(self,raw,profile="bt709",range_name="limited"):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"clip.mp4"
            path.write_bytes(raw)
            original=hashlib.sha256(raw).hexdigest()
            r=subprocess.run([sys.executable,"-B",str(ROOT/"avc_color_tag_audit.py"),
                            str(path),"--profile",profile,"--range",range_name],
                            capture_output=True,text=True,timeout=70)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),original)
            return r.returncode,json.loads(r.stdout) if r.stdout else None

    def test_consistent_bt709_and_hlg(self):
        for raw,p in ((self.bt709,"bt709"),(self.hlg,"bt2020-hlg")):
            rc,r=self.invoke(raw,p)
            self.assertEqual((rc,r["container_nclx"]["pass"],r["avc_stream"]["pass"]),(0,True,True))

    def test_only_container_transfer_changed(self):
        rc,r=self.invoke(patch(self.bt709,1,16,1))
        self.assertEqual((rc,r["container_nclx"]["observed"][1],r["avc_stream"]["pass"]),(1,16,True))

    def test_only_elementary_layer_wrong_against_contract(self):
        rc,r=self.invoke(patch(self.hlg,1,1,1))
        self.assertEqual((rc,r["container_nclx"]["pass"],r["avc_stream"]["observed"][1]),(1,True,"arib-std-b67"))

    def test_range_failure(self):
        rc,r=self.invoke(patch(self.bt709,1,1,1,True))
        self.assertEqual((rc,r["container_nclx"]["pass"],r["avc_stream"]["pass"]),(1,False,True))

    def test_malformed_file(self):
        self.assertEqual(self.invoke(self.bt709[:79])[0],2)
