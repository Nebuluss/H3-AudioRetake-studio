"""CPU-only scene scan tests. Synthetic fixtures, no installed VAD required."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import scene_scan as ss


class ScanLogicTests(unittest.TestCase):
    def test_short_pauses_stay_inside_phrases(self):
        quiet = np.full(500, -70.)
        for a,b in [(40,100),(108,170),(184,250),(272,340),(372,450)]:
            quiet[a:b] = -22
        spans, unstable = ss._energy(quiet)
        self.assertFalse(unstable)
        self.assertEqual(spans, [(.34,2.56), (2.66,3.46), (3.66,4.56)])
        flat = np.full(300, -24.)
        self.assertTrue(ss._energy(flat)[1])

    def test_exact_cuts_and_flags(self):
        warnings = []
        lines = ss._lines([(0,.5),(.5,1.58),(2,10)], [.5,1.5], [[2.3,3]],
                          [[2.5,2.9]], [], warnings)
        self.assertEqual([(r["start"],r["end"]) for r in lines],
                         [(0,.5),(.5,1.5),(1.5,1.58),(2,10)])
        self.assertFalse(lines[0]["flags"])
        self.assertIn("cut_in_line", lines[1]["flags"])
        self.assertIn("too_short", lines[2]["flags"])
        self.assertEqual(set(lines[-1]["flags"]), {"split_manually","transition","sustained_voice"})
        self.assertFalse(warnings)

    def test_many_suggestions_are_capped(self):
        warnings = []
        lines = ss._lines([(0,300)], list(range(1,300)), [], [], [], warnings)
        self.assertEqual(len(lines), 256)
        self.assertTrue(warnings)

    def test_invalid_mode_media_clock_and_duration(self):
        with self.assertRaises(ValueError):
            ss.scan("missing", "unknown")
        with self.assertRaises(ValueError):
            ss.scan("missing", "animation")
        for duration, start in [(601,0), (0,0), ("NaN",0), (12,14), (3,"inf")]:
            meta = {"format":{"duration":duration},
                    "streams":[{"codec_type":"video","start_time":start}]}
            with patch.object(ss, "_run", return_value=json.dumps(meta).encode()):
                with self.assertRaises(ValueError):
                    ss.scan(__file__, "dialogue")

    def test_empty_audio(self):
        x = np.zeros(2 * ss.RATE, dtype="f")
        for mode in ss.MODES:
            with patch.object(ss, "_silero", return_value=None):
                spans, protected, method, flags = ss._phrases(x, mode, False, [])
            self.assertFalse(spans)
            self.assertFalse(protected)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
class ScanMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.source = cls.root/"movie with spaces.mp4"
        cls.no_audio = cls.root/"silent.mp4"
        cls.voice = cls.root/"voice.wav"
        cls.short = cls.root/"short.wav"
        cls.late = cls.root/"late.mov"
        cls.vfr = cls.root/"variable.mp4"

        def run(*args, data=None):
            subprocess.run(["ffmpeg","-v","error","-nostdin",*map(str,args)],
                           input=data, check=True, timeout=30)

        # Flash on two exposures, actual cut at 1.5 s, then a 0.5 s dissolve.
        frames = np.full((96,72,128), 30, dtype="u1")
        frames[10:12] = 235
        frames[36:60] = 195
        frames[60:72] = np.linspace(195,60,14)[1:-1,None,None]
        frames[72:] = 60
        run("-f","rawvideo","-s","128x72","-pix_fmt","gray","-framerate","24","-i","-",
            "-c:v","libx264","-pix_fmt","yuv420p",cls.no_audio,data=frames.tobytes())
        run("-f","lavfi","-i",r"aevalsrc=.5*sin(2*PI*440*t)*between(t\,.3\,3.6):s=16000:d=4",cls.voice)
        run("-i",cls.voice,"-t","2",cls.short)
        run("-i",cls.no_audio,"-i",cls.voice,"-c:v","copy","-c:a","aac",cls.source)
        run("-i",cls.no_audio,"-itsoffset","0.5",
            "-i",cls.short,"-c:v","copy","-c:a","pcm_s16le","-f","mov",cls.late)
        run("-i",cls.no_audio,"-vf",r"select='gte(n,24)+not(mod(n,2))'",
            "-fps_mode","vfr","-c:v","libx264",cls.vfr)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_video_only_flash_cut_and_dissolve(self):
        result = ss.scan(self.no_audio,"animation")
        self.assertEqual(result["cuts"], [1.5])
        self.assertFalse(result["lines"])
        self.assertTrue(any("manual" in w for w in result["warnings"]))
        self.assertEqual(len(result["transitions"]), 1)
        a,b = result["transitions"][0]
        self.assertAlmostEqual(a, 2.5, delta=.15)
        self.assertAlmostEqual(b, 3., delta=.15)
        self.assertEqual(ss.scan(self.vfr,"dialogue")["cuts"], [1.5])
        json.dumps(result, allow_nan=False)

    def test_voice_activity_is_anchored_to_the_original_timeline(self):
        with patch.object(ss, "_silero", return_value=[(.30,1.95)]):
            result = ss.scan(self.late, "dialogue")
        self.assertEqual(result["method"], "Silero VAD v6")
        self.assertEqual([(r["start"],r["end"]) for r in result["lines"]], [(.8,1.5),(1.5,2.45)])

    def test_protect_an_active_note_even_when_vad_is_silent(self):
        with patch.object(ss, "_silero", return_value=[(.30,.70),(2.4,3.45)]):
            result = ss.scan(self.source, "singing", self.voice)
        self.assertTrue(any(a<=1 and b>=2 for a,b in result["protected"]))
        self.assertEqual(len(result["lines"]), 2)
        left,right = result["lines"]
        self.assertLess(left["start"], .3)
        self.assertGreater(right["end"], 3.6)
        self.assertEqual(left["end"], 1.5)
        self.assertEqual(right["start"], 1.5)
        for seg in result["lines"]:
            self.assertIn("sustained_voice",seg["flags"])
            self.assertNotIn("mixed_audio",seg["flags"])
        self.assertIn("transition",right["flags"])
        json.dumps(result, allow_nan=False)

    def test_no_model_energy_and_manual_fallback(self):
        with patch.object(ss, "_silero", return_value=None):
            for mode in ss.MODES:
                result = ss.scan(self.source, mode)
                self.assertTrue(result["warnings"])
                self.assertTrue(result["lines"])
                for seg in result["lines"]:
                    self.assertLess(seg["start"],seg["end"])
                    self.assertFalse(seg["start"] < 1.5 < seg["end"])
                    self.assertEqual("manual" in seg["flags"], mode=="animation")
                    self.assertEqual("mixed_audio" in seg["flags"], mode=="singing")

    def test_reject_misaligned_stem_and_missing_picture(self):
        for bad in (self.source, self.short):
            with self.assertRaises(ValueError):
                ss.scan(self.source, "singing", bad)
        with self.assertRaises(ValueError):
            ss.scan(self.voice,"dialogue")
