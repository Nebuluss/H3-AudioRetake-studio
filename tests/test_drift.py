"""Synthetic, CPU-only checks for whole-source audio timing."""
import array
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_retake import digest, ffmpeg
from timing import shift_audio


RATE = 48000
DURATION = 10.01  # 300 picture frames at 30000/1001
MARKS = (.50, 4.50, 8.50)


def samples(path):
    return array.array('f', ffmpeg('-i', path, '-vn', '-ac', '1', '-ar', RATE, '-f', 'f32le', '-'))


def onset(data, expected):
    start = round((expected - .08) * RATE)
    for i, value in enumerate(data[start:start+round(.16*RATE)], start):
        if abs(value) > .2:
            return i / RATE
    raise AssertionError(f'No marker near {expected:.3f}s')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg')
class DriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.source = cls.root/'late.mp4'
        cls.short = cls.root/'short.mp4'
        cls.silence = cls.root/'silence.mp4'
        cls.tone = cls.root/'tone.mp4'
        marks = '+'.join(f'between(t\\,{t}\\,{t+.09})' for t in MARKS)

        def generate(path, signal, delay=0, duration=10):
            ffmpeg('-f','lavfi','-i','color=blue:s=96x64:r=30000/1001:d=10',
                   '-itsoffset',delay,'-f','lavfi','-i',f'aevalsrc={signal}:s={RATE}:d={duration}',
                   '-c:v','libx264','-c:a','aac','-aac_coder','fast',path)

        generate(cls.source, f'0.55*sin(2*PI*440*t)*({marks})', delay=.25)
        generate(cls.short, '0.55*sin(2*PI*440*t)', duration=.25)
        generate(cls.silence, '0')
        generate(cls.tone, '0.55*sin(2*PI*440*t)')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_linear_drift_both_directions_and_small_correction(self):
        for i, (start, end) in enumerate([(-110, 210), (125, -235), (0, 12), (-130, 0)]):
            with self.subTest(start=start, end=end):
                out = self.root/f'drift{i}.mp4'
                shift_audio(self.source, out, start, end_offset_ms=end)
                self.assertEqual(digest(self.source, 'v'), digest(out, 'v'))
                # The sample count alone cannot detect invalid timestamps.
                probe = subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
                    '-show_entries','stream=start_time,duration','-of','json',str(out)])
                info = json.loads(probe)['streams'][0]
                self.assertAlmostEqual(float(info['start_time']), 0, delta=.001)
                self.assertAlmostEqual(float(info['duration']), DURATION, delta=.001)
                audio = samples(out)
                self.assertLess(abs(len(audio) - RATE*DURATION), 1024)
                stretch = 1 + (end-start)/(1000*DURATION)
                expected = [(t+.25)*stretch + start/1000 for t in MARKS]
                found = [onset(audio, t) for t in expected]
                # atempo is content dependent, so check both absolute placement
                # and the change in delay between the first and last markers.
                for actual, target in zip(found, expected):
                    self.assertAlmostEqual(actual, target, delta=.024)
                tolerance = .008 if end-start == 12 else .012
                self.assertAlmostEqual(found[-1]-found[0], expected[-1]-expected[0], delta=tolerance)

    def test_packet_gap_keeps_the_next_event_on_the_picture_clock(self):
        source, out = self.root/'gap.mp4', self.root/'gap-fix.mp4'
        ffmpeg('-f','lavfi','-i','color=blue:s=96x64:r=24:d=3',
               '-f','lavfi','-i',f'aevalsrc=0.5*sin(2*PI*440*t)*between(t\\,1.6\\,1.7):s={RATE}:d=3',
               '-af',"aselect='not(between(t,0.7,1.2))'",'-c:v','libx264','-c:a','aac',source)
        shift_audio(source, out, 100)
        self.assertAlmostEqual(onset(samples(out), 1.7), 1.7, delta=.001)

    def test_short_audio_can_still_be_partially_audible(self):
        out = self.root/'partial.mp4'
        shift_audio(self.short, out, -100)
        data = samples(out)
        self.assertGreater(max(data[:RATE//10]), .2)
        self.assertLess(max(map(abs,data[RATE//4:])), .001)

    def test_pitch_and_tail(self):
        out = self.root/'tone-fix.mp4'
        shift_audio(self.tone, out, 0, end_offset_ms=400)
        data = samples(out)
        tone = data[RATE:RATE*6]
        cycles = sum(a < 0 <= b for a,b in zip(tone,tone[1:]))
        self.assertAlmostEqual(cycles / 5, 440, delta=1)
        self.assertGreater(max(data[-RATE//10:]), .2)

    def test_equal_offsets_are_the_same_as_a_fixed_shift(self):
        a, b = self.root/'slip.mp4', self.root/'equal.mp4'
        shift_audio(self.source, a, -250)
        shift_audio(self.source, b, -250, end_offset_ms=-250)
        self.assertEqual(digest(a, 'a'), digest(b, 'a'))
        data = samples(b)
        for t in MARKS:
            self.assertAlmostEqual(onset(data,t), t, delta=.001)

    def test_reject_silent_result_and_invalid_offsets(self):
        dest = self.root/'never.mp4'
        for source, start, end in [
                (self.short,-400,None), (self.short,-400,-350), (self.silence,40,None),
                (self.source,0,0), (self.source,0,501), (self.source,0,-501),
                (self.source,0,False), (self.source,100,'100'), (self.source,0,math.nan),
                (self.source,-1900,-2001), (self.source,2001,1900)]:
            with self.subTest(source=source.name,start=start,end=end):
                with self.assertRaises(ValueError):
                    shift_audio(source,dest,start,end_offset_ms=end)
                self.assertFalse(dest.exists())
