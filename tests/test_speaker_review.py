"""CPU-only speaker review fixtures. No downloads, models or personal media."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import speaker_review as sr

try:
    import cv2
except ImportError:
    cv2 = None


P = Path(__file__)
POINT = [.25, .5]
BAD = dict(valid=False, confidence=None, distance=None, correction_ms=None, reason='No timing match.')
GOOD = dict(valid=True, confidence=6., distance=12., correction_ms=-80, reason='')


def face(x=50):
    return np.array([x-25, 20, 50, 60, x-10, 40, x+10, 40,
                     x, 50, x-9, 60, x+9, 60, .92], dtype='f')


def follow(series, point=None):
    cv = SimpleNamespace(dnn=SimpleNamespace(DNN_BACKEND_OPENCV=3, DNN_TARGET_CPU=0),
                         FaceDetectorYN=Mock())
    detector = cv.FaceDetectorYN.create.return_value
    detector.detect.side_effect = [(1, rows) for rows in series]
    frames = np.zeros((2*len(series), 100, 200, 3), 'u1')
    result = sr._follow(cv, frames, P, point)
    assert cv.FaceDetectorYN.create.call_args.args[-1] == cv.dnn.DNN_TARGET_CPU
    return result


class SpeakerTests(unittest.TestCase):
    def test_validate_before_decode(self):
        with patch.object(sr, '_audio') as audio:
            for a, b in ((True, 1), (-.1, 1), (0, 0), (0, float('nan')), (0, 7.293)):
                with self.assertRaises(ValueError):
                    sr.review(P, a, b, 'dialogue', P, None)
            for p in ([1.2, .4], [.2, float('nan')], [False, .3], [], 'x'):
                with self.assertRaises(ValueError):
                    sr.review(P, 0, 1, 'dialogue', P, None, p)
            with self.assertRaises(ValueError):
                sr.review(P, 0, 1, 'unknown', P, None)
            for mode, p in [('animation', None), ('animation', POINT), ('singing', None)]:
                result = sr.review(P, 0, 7.042, mode, P, Mock(), p)
                self.assertEqual(result['point'], p)
                self.assertIsNone(result['score'])
            result = sr.review(P, 0, 2, 'dialogue', None, None)
            self.assertIsNone(result['point'])
            self.assertIn('YuNet', result['reason'])
            audio.assert_not_called()

    def test_activity_is_only_a_suggestion(self):
        self.assertEqual(sr._choose([2., .1], [None, None]), 0)
        self.assertEqual(sr._choose([.1, 2.], [BAD, GOOD]), 1)
        self.assertEqual(sr._choose([.48, .1], [GOOD, BAD]), 0)
        self.assertIsNone(sr._choose([.48, .1], [None, None]))
        self.assertIsNone(sr._choose([.1, 2.], [GOOD, BAD]))
        self.assertIsNone(sr._choose([.1, 2.], [GOOD, GOOD]))
        self.assertIsNone(sr._choose([.9, 3.], [BAD, GOOD]))
        self.assertIsNone(sr._choose([.1], [GOOD]))
        self.assertEqual(sr._choose([2.], [None]), 0)

    def test_manual_choice_and_rejection_of_jumps(self):
        rows = [face(153), face(50)]
        tracks, _, _ = follow([rows]*6)
        self.assertEqual(len(tracks), 2)
        self.assertEqual(sr._center(tracks[0][0][1])[0], 50)
        tracks, _, _ = follow([rows]*6, [.76, .5])
        self.assertEqual(len(tracks), 1)
        self.assertEqual(sr._center(tracks[0][0][1])[0], 153)
        for series, p in (([rows], [.5, .5]), ([[face(), face(51)]], POINT),
                          ([[face()], rows], None), ([[face()], [face(130)]], None),
                          ([rows]*15 + [None]*3 + [rows]*15, None),
                          ([[face()]] + [None] + [[face()]], POINT)):
            tracks, _, reason = follow(series, p)
            self.assertIsNone(tracks)
            self.assertTrue(reason)
        tracks, coverage, _ = follow([rows]*4 + [None] + [rows]*5)
        self.assertAlmostEqual(coverage, .9)
        np.testing.assert_array_equal(sr._boxes(tracks[1], 20), [[153., 50., 60.]]*20)
        edge = face()
        edge[11] = 110
        self.assertIsNone(follow([[edge]])[0])

    @unittest.skipUnless(cv2 is not None, 'OpenCV')
    def test_motion_compensation_distinguishes_local_mouth_change(self):
        rng = np.random.default_rng(42)
        texture = rng.integers(70, 170, (100, 200, 3), dtype='u1')
        # Move the whole image and detected face together. Add alternating mouth
        # openings to the same sequence and verify the residual increases.
        frames = np.stack([np.roll(texture, i, axis=1) for i in range(28)])
        track = [(i, face(50+i)) for i in range(0, 28, 2)]
        self.assertLess(sr._activity(cv2, frames, track), .05)
        for i, frame in enumerate(frames):
            height = 1 if (i // 2) % 2 == 0 else 6
            cv2.ellipse(frame, (50+i, 60), (10, height), 0, 0, 360, (10, 10, 10), -1)
        self.assertGreater(sr._activity(cv2, frames, track), .7)

    @unittest.skipUnless(cv2 is not None, 'OpenCV')
    def test_seek_points_use_same_mouth_and_ignore_uniform_changes(self):
        source = np.full((48, 100, 200, 3), 30, 'u1')
        track = [(i, face()) for i in range(0, len(source), 2)]
        reference = sr._visual_reference(cv2, source, track)
        self.assertEqual(sr._visual_checks(cv2, source, reference), [])
        self.assertEqual(sr._visual_checks(cv2, source + 24, reference), [])
        repair = source.copy()
        repair[:, 55:70, 135:165] = 220  # a different person
        self.assertEqual(sr._visual_checks(cv2, repair, reference), [])
        for i, value in [(0, 100), (7, 230), (13, 210), (16, 200), (24, 180), (35, 38)]:
            repair[i, 57:69, 42:58] = value
        repair[16, 72:86, 40:60] = 210  # jaw also changed
        checks = sr._visual_checks(cv2, repair, reference)
        self.assertEqual([c['time'] for c in checks], [7/25, 16/25, 24/25])
        self.assertEqual([c['jaw_static'] for c in checks], [True, False, True])
        for c in checks:
            self.assertEqual(c, dict(time=c['time'], x=.25, y=.6, jaw_static=c['jaw_static']))
        json.dumps(checks, allow_nan=False)

    @unittest.skipUnless(cv2 is not None, 'OpenCV')
    def test_offscreen_jaw_is_never_flagged_as_static(self):
        source = np.zeros((10, 72, 200, 3), 'u1')
        reference = sr._visual_reference(cv2, source, [(0, face())])
        repair = source.copy()
        repair[4, 57:69, 42:58] = 160
        checks = sr._visual_checks(cv2, repair, reference)
        self.assertEqual(len(checks), 1)
        self.assertFalse(checks[0]['jaw_static'])

    @unittest.skipUnless(cv2 is not None, 'OpenCV')
    def test_seek_one_frame_earlier_only_for_near_equal_adjacent_peaks(self):
        source = np.zeros((32, 100, 200, 3), 'u1')
        reference = sr._visual_reference(cv2, source, [(0, face())])
        repair = source.copy()
        for i, level in [(3, 196), (4, 200), (9, 176), (10, 180), (21, 135), (22, 160)]:
            repair[i, 57:69, 42:58] = level
        # Moving 10 to 9 would violate the separation from 3. The last peak
        # has a much weaker neighbour, so it remains on frame 22.
        checks = sr._visual_checks(cv2, repair, reference)
        self.assertEqual([c['time'] for c in checks], [3/25, 10/25, 22/25])

    @unittest.skipUnless(cv2 is not None and hasattr(cv2, 'FaceDetectorYN'), 'OpenCV with YuNet')
    def test_manual_target_shared_even_if_first_score_rejected(self):
        frames = np.zeros((50, 100, 200, 3), 'u1')
        frames[:, :, :100, 0] = 192
        samples = np.linspace(-.2, .2, 32000, dtype='f')
        trajectory = {}
        scorer = Mock()
        scorer.score.side_effect = [BAD, GOOD]
        with patch.object(sr, '_audio', return_value=samples) as audio, \
             patch.object(sr, '_video', return_value=frames) as video, \
             patch.object(sr, '_follow', return_value=follow([[face(), face(150)]]*25, POINT)) as detect, \
             patch.object(sr, '_speech') as speech:
            def check(start, end, point=POINT):
                return sr.review(P, start, end, 'singing', P, scorer, point, 'clip.wav', trajectory=trajectory)
            source = check(4., 6.)
            self.assertEqual(source['score'], BAD)
            self.assertEqual(source['visual_checks'], [])
            self.assertEqual(source['side'], 'manual')
            self.assertEqual(source['point'], POINT)
            self.assertFalse(trajectory['failed'])
            source['point'][0] = .7
            frames[12, 57:69, 42:58] = [192, 230, 230]
            result = check(0., 1.96)
            self.assertEqual(result['point'], POINT)
            self.assertEqual(result['score'], GOOD)
            self.assertEqual(result['visual_checks'], [dict(time=.48, x=.25, y=.6, jaw_static=True)])
            json.dumps(result, allow_nan=False)
            detect.assert_called_once()
            speech.assert_not_called()
            for item in audio.call_args_list:
                self.assertEqual(item.args, ('clip.wav', 0, 2., 50))
            for call in scorer.score.call_args_list:
                pixels, sound = call.args
                self.assertEqual(pixels.shape, (50, 224, 224, 3))
                self.assertEqual(pixels.dtype, np.uint8)
                self.assertEqual(pixels[0, 112, 112, 0], 192)
                self.assertIs(sound, samples)
                self.assertEqual(call.kwargs['radius'], 12)
            self.assertIsNone(check(0., 2., [.7, .4])['score'])
            self.assertIsNone(check(0., 1.8)['score'])
            video.return_value = frames[:, :, :100]
            self.assertIn('framing', check(0., 2.)['reason'])
            self.assertEqual(scorer.score.call_count, 2)

    @unittest.skipUnless(cv2 is not None and hasattr(cv2, 'FaceDetectorYN'), 'OpenCV with YuNet')
    def test_failed_track_never_retargets_next_take(self):
        trajectory = {}
        with patch.object(sr, '_audio', return_value=np.ones(32000, dtype='f') * .1), \
             patch.object(sr, '_speech', return_value=[]), patch.object(sr, '_video') as video:
            source = sr.review(P, 0, 2, 'dialogue', P, None, trajectory=trajectory)
            self.assertIn('speech', source['reason'])
            self.assertTrue(trajectory['failed'])
            result = sr.review(P, 0, 2, 'dialogue', P, None, POINT, trajectory=trajectory)
            self.assertIsNone(result['point'])
            self.assertIn('trajectory', result['reason'])
            video.assert_not_called()

    @unittest.skipUnless(cv2 is not None and hasattr(cv2, 'FaceDetectorYN'), 'OpenCV with YuNet')
    def test_motion_without_optional_models(self):
        with patch.object(sr, '_audio', return_value=np.ones(14080, dtype='f') * .1), \
             patch.object(sr, '_video', return_value=np.zeros((22, 100, 200, 3), 'u1')), \
             patch.object(sr, '_follow', return_value=follow([[face(), face(150)]]*11)), \
             patch.object(sr, '_activity', side_effect=[.1, 2.]), \
             patch.object(sr, '_speech', return_value=None):
            result = sr.review(P, 0, .88, 'dialogue', P, None)
            self.assertEqual(result['point'], [.75, .5])
            self.assertEqual(result['side'], 'right')
            self.assertIsNone(result['score'])
            self.assertIn('unavailable', result['reason'])
            json.dumps(result, allow_nan=False)

    def test_one_missing_video_frame_only(self):
        info = b'{"streams":[{"width": 640, "height": 80}]}'
        frames = np.arange(4*640*80*3, dtype='u1').reshape(4, 80, 640, 3)
        with patch.object(sr, '_run', side_effect=[info, frames.tobytes()]*2):
            out = sr._video(P, 0, .2, 5)
            self.assertEqual(len(out), 5)
            np.testing.assert_array_equal(out[3], out[4])
            with self.assertRaisesRegex(ValueError, 'ends'):
                sr._video(P, 0, .24, 6)

    @unittest.skipUnless(cv2 is not None, 'OpenCV')
    def test_mid_selection_cut_veto_skips_flashes_and_smooth_changes(self):
        frames = np.ones((24, 72, 128, 3), 'u1') * 24
        frames[10:12] = 240
        self.assertFalse(sr._cut(cv2, frames))
        frames[:] = np.linspace(20, 220, len(frames))[:, None, None, None]
        self.assertFalse(sr._cut(cv2, frames))
        frames[12:] = [160, 10, 40]
        self.assertTrue(sr._cut(cv2, frames))
        if not hasattr(cv2, 'FaceDetectorYN'):
            return
        with patch.object(sr, '_audio', return_value=np.ones(15360, dtype='f') * .1), \
             patch.object(sr, '_video', return_value=frames), patch.object(sr, '_follow') as detect:
            result = sr.review(P, 0., .96, 'dialogue', P, Mock(), POINT)
            self.assertIn('cut', result['reason'])
            self.assertIsNone(result['score'])
            detect.assert_not_called()

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_ffmpeg_offset_audio_and_fps(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'delayed.mkv'
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                            'color=c=red:size=160x90:r=24:d=1.5', '-itsoffset', '0.25',
                            '-f', 'lavfi', '-i', 'sine=frequency=500:sample_rate=16000:duration=1.25',
                            '-c:a', 'pcm_s16le', '-c:v', 'ffv1', str(p)], check=True)
            frames = sr._video(p, .16, 1, 25)
            self.assertEqual(frames.shape, (25, 360, 640, 3))
            self.assertGreater(frames[0, 1, 1, 2], 245)  # BGR
            first = sr._audio(p, 0, 1, 25)
            self.assertEqual(first.dtype, np.float32)
            self.assertLess(float(np.max(abs(first[:3950]))), .001)
            self.assertGreater(float(np.max(abs(first[4010:4300]))), .05)
            second = sr._audio(p, .16, 1, 25)
            self.assertLess(float(np.max(abs(second[:1400]))), .001)
            self.assertGreater(float(np.max(abs(second[1460:1750]))), .05)


if __name__ == '__main__':
    unittest.main()
