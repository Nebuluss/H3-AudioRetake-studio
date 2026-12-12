"""Run with python -m unittest discover -s tests, from the node directory."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from mouth_path import AudioRetakeMouthPath, boxes_for_clip
from timing import shift_audio

ROOT = Path(__file__).resolve().parents[1]
KEYS = [{"frame": 2, "x1": 20, "y1": 30, "x2": 80, "y2": 90},
        {"frame": 10, "x1": 40, "y1": 10, "x2": 120, "y2": 50}]


class PathTests(unittest.TestCase):
    def test_interpolation(self):
        boxes = list(boxes_for_clip(json.dumps(KEYS), 14))
        self.assertEqual(boxes[0], boxes[2])
        self.assertEqual(boxes[6], [30, 20, 100, 70])
        self.assertEqual(boxes[13], boxes[10])

    def test_reject_bad_keyframes(self):
        for keys in [[], [KEYS[0]]*2, KEYS[::-1], [dict(KEYS[0], x1=-1)],
                     [dict(KEYS[0], frame=14)], [dict(KEYS[0], x2=float("nan"))]]:
            with self.assertRaises(ValueError):
                list(boxes_for_clip(json.dumps(keys), 14))

    @unittest.skipUnless(all(importlib.util.find_spec(m) for m in ['cv2','torch','numpy']), "Requires ComfyUI dependencies")
    def test_mask_tensor(self):
        masks, = AudioRetakeMouthPath().build(json.dumps(KEYS), 14, 3)
        self.assertEqual(tuple(masks.shape), (14,512,512))
        self.assertTrue(0 <= masks.min() < masks.max() <= 1.00001)
        self.assertGreater(masks[0,60,30], .9)
        self.assertLess(masks[13,60,30], .01)
        self.assertGreater(masks[13,30,85], .9)


def ffmpeg(*args):
    return subprocess.check_output(['ffmpeg','-nostdin','-v','error',*map(str,args)])


def digest(path, stream):
    return hashlib.sha256(ffmpeg('-i', path, '-map', '0:'+stream+':0', '-c', 'copy', '-f', 'data', '-')).digest()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg')
class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.folder = cls.root/'AudioRepairStudio'
        cls.folder.mkdir()
        cls.source = cls.folder/'test.mp4'
        cls.video = cls.folder/'repair.mp4'
        cls.mix = cls.folder/'mix.wav'
        ffmpeg('-f','lavfi','-i','color=blue:s=96x64:r=24:d=2',
               '-f','lavfi','-i','aevalsrc=if(between(t\\,0.75\\,0.85)\\,0.5*sin(2*PI*440*t)\\,0):s=48000:d=2',
               '-c:v','libx264','-c:a','aac',cls.source)
        ffmpeg('-f','lavfi','-i','color=red:s=96x64:r=24:d=1','-c:v','libx264',cls.video)
        ffmpeg('-f','lavfi','-i','sine=frequency=445:sample_rate=48000:duration=2','-ac','2', cls.mix)
        from aiohttp import web
        server = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=types.SimpleNamespace(routes=web.RouteTableDef())))
        paths = types.SimpleNamespace(get_input_directory=lambda:str(cls.root),get_output_directory=lambda:str(cls.root))
        spec = importlib.util.spec_from_file_location('test_studio',ROOT/'__init__.py')
        cls.app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'folder_paths': paths, 'server': server, 'test_studio': cls.app}):
            spec.loader.exec_module(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_shift_both_signs(self):
        import array
        for ms in (-250, 125):
            dest = self.folder/f"{ms}.mp4"
            shift_audio(self.source, dest, ms)
            self.assertEqual(digest(self.source, 'v'), digest(dest, 'v'))
            samples = array.array('f',ffmpeg('-i',dest,'-vn','-ac','1','-ar','48000','-f','f32le','-'))
            first = next(i for i,v in enumerate(samples) if abs(v)>.2)
            self.assertLess(abs(first/48000-(.75+ms/1000)),.001)
            self.assertLess(abs(len(samples)-96000),1024)

    def test_source_audio_and_end_exclusive_picture(self):
        turns = [dict(repair=self.video.name, start=s, end=e, clipStart=s)
                 for s,e in [(.25,.5),(1,1.25)]]
        url = self.app.build_export(dict(source=self.source.name, keepSourceAudio=True, turns=turns))
        path = self.folder/'exports'/url.split('/')[-1]
        self.assertEqual(digest(self.source,'a'), digest(path,'a'))
        raw = ffmpeg('-i',path,'-vf','scale=1:1','-pix_fmt','rgb24','-f','rawvideo','-')
        self.assertEqual(len(raw),48*3)
        self.assertEqual([i for i in range(48) if raw[3*i]>raw[3*i+2]],list(range(6,12))+list(range(24,30)))

    def test_suggestion_only_accepts_local_tracked_previews(self):
        args = dict(oval=KEYS[0], frames=24, anchor=0)
        for invalid in ['../track_00004_.mp4', self.video.name, 'track_selection_123_.mp4', None]:
            with self.assertRaises(ValueError):
                self.app.build_suggestion(dict(args, crop=invalid))
        tracked = self.folder/'track_12345_.mp4'
        shutil.copyfile(self.video, tracked)
        with patch.object(self.app.folder_paths, 'models_dir', str(self.root), create=True):
            with self.assertRaisesRegex(ValueError, 'YuNet'):
                self.app.build_suggestion(dict(args, crop=tracked.name))

    def test_drift_endpoint_and_edge_validation(self):
        url = self.app.build_shift(dict(source=self.source.name, offsetMs=0, endOffsetMs=-75))
        dest = self.folder/'exports'/url.split('/')[-1]
        self.assertEqual(digest(self.source, 'v'), digest(dest, 'v'))
        for invalid in [True, "100", 101, float('nan'), 0]:
            with self.assertRaises(ValueError):
                self.app.build_shift(dict(source=self.source.name, offsetMs=0, endOffsetMs=invalid))

    def test_variable_rate_picture_keeps_timestamps(self):
        variable = self.folder/'vfr.mp4'
        ffmpeg('-i', self.source, '-vf', "select='lt(n,24)+not(mod(n,2))'",
               '-fps_mode', 'vfr', '-c:v', 'libx264', '-c:a', 'copy', variable)
        url = self.app.build_export(dict(source=variable.name, repair=self.video.name,
                                         keepSourceAudio=True, start=1.0, end=1.5, clipStart=1.0))
        dest = self.folder/'exports'/url.split('/')[-1]
        def clock(path):
            output = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                               '-show_entries', 'frame=pts_time', '-of', 'json', str(path)])
            return [float(f['pts_time']) for f in json.loads(output)['frames']]
        times = clock(variable)
        self.assertEqual(len(times), 36)
        self.assertEqual(times, clock(dest))
        self.assertEqual(digest(variable,'a'), digest(dest,'a'))
        pixels = ffmpeg('-i', dest, '-vf','scale=1:1','-pix_fmt','rgb24','-fps_mode','passthrough',
                        '-f','rawvideo','-')
        self.assertEqual([pixels[3*i] > pixels[3*i+2] for i in range(len(times))],
                         [1 <= t < 1.5 for t in times])

    def test_mixed_audio_still_works(self):
        url = self.app.build_export(dict(source=self.source.name,audio=self.mix.name,
                                         start=0,end=2,clipStart=0))
        self.assertEqual(digest(self.source,'v'), digest(self.folder/'exports'/url.split('/')[-1],'v'))

    def test_sparse_mono_mix(self):
        # A mostly silent mono track can stall the default AAC two-loop coder at 192k.
        url = self.app.build_export(dict(source=self.source.name, audio=self.source.name,
                                         start=0,end=2,clipStart=0))
        self.assertEqual(digest(self.source,'v'), digest(self.folder/'exports'/url.split('/')[-1],'v'))

    def test_unsupported_guide_and_bad_requests(self):
        from timing import source_audio_options
        with self.assertRaises(ValueError):
            source_audio_options(self.video, 0)
        with self.assertRaises(ValueError):
            self.app.build_export(dict(source=self.source.name, keepSourceAudio=True,
                                       start=0, end=2, clipStart=0))
        with self.assertRaises(ValueError):
            self.app.build_export(dict(source=self.source.name, keepSourceAudio="true"))

    def test_invalid_export(self):
        for ms in (True, None, 0, float('nan'), -2300, 2000, '10'):
            with self.assertRaises(ValueError):
                self.app.build_shift(dict(source=self.source.name, offsetMs=ms))
        with self.assertRaises(ValueError):
            self.app.build_shift(dict(source='../test.mp4', offsetMs=100))
        with self.assertRaises(ValueError):
            self.app.build_export(dict(source=self.source.name, keepSourceAudio=True, audio=self.source.name))
