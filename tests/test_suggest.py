"""Deterministic CPU-independent checks. No video, weights or model downloads."""
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

from mouth_path import boxes_for_clip
from mouth_suggest import suggest_path


OVAL = dict(x1=190.25, y1=180.5, x2=310.75, y2=260.5)
P = Path(__file__)


def fake_path(positions, anchor=0, oval=OVAL):
    with patch('mouth_suggest._observe', return_value=positions):
        return suggest_path(P, P, oval, anchor, len(positions))


def detection(confidence=.91):
    return [0.] * 10 + [225., 218., 275., 222., confidence]


def mock_cv():
    # Keep optional OpenCV out of the test dependency set.
    cv = types.SimpleNamespace(
        dnn=types.SimpleNamespace(DNN_BACKEND_OPENCV=3, DNN_TARGET_CPU=0),
        FaceDetectorYN=Mock(), VideoCapture=Mock(), CAP_PROP_FPS=5, error=RuntimeError,
    )
    cap = cv.VideoCapture.return_value
    cap.get.return_value = 24
    cap.read.return_value = (True, types.SimpleNamespace(shape=(512,512,3)))
    detector = cv.FaceDetectorYN.create.return_value
    detector.detect.return_value = (1, [detection()])
    return cv, cap, detector


class SuggestTests(unittest.TestCase):
    def test_motion_and_exact_anchor(self):
        # The drawn oval is intentionally offset from the detected mouth.
        points = [(226+i*.5, 226-i*.25) for i in range(100)]
        result = fake_path(points, anchor=23)
        pins = result['pins']
        self.assertTrue(10 <= len(pins) <= 25)
        self.assertEqual(pins[0]['frame'], 0)
        self.assertEqual(pins[-1]['frame'], 99)
        self.assertIn(dict(frame=23, **OVAL), pins)
        self.assertEqual(result['detected'], 100)
        self.assertEqual(result['missing'], [])
        boxes = list(boxes_for_clip(json.dumps(pins, allow_nan=False), 107))
        self.assertEqual(boxes[23], list(OVAL.values()))
        self.assertAlmostEqual(boxes[47][0]-OVAL['x1'], 12)
        self.assertAlmostEqual(boxes[47][1]-OVAL['y1'], -6)
        self.assertEqual(boxes[-1], boxes[99])  # H3 end padding
        for x1, y1, x2, y2 in boxes:
            self.assertAlmostEqual(x2-x1, 120.5)
            self.assertAlmostEqual(y2-y1, 80)

    def test_single_frame_and_reverse_drag(self):
        self.assertEqual(fake_path([(250,220)], oval=dict(x1=300,y1=260,x2=200,y2=180)),
                         dict(pins=[dict(frame=0,x1=200,y1=180,x2=300,y2=260)], detected=1, missing=[]))

    def test_median_rejects_jitter(self):
        points = [(250,220)] * 30
        points[12] = (269,217)
        self.assertIn(dict(frame=12, **OVAL), fake_path(points)['pins'])

    def test_short_gaps_and_crop_limits(self):
        points = [(200+i*3,220) for i in range(100)]
        for idx in (0, 5, 6, 7, 8, 99):
            points[idx] = None
        oval = dict(x1=135, y1=195, x2=265, y2=245)
        result = fake_path(points, anchor=2, oval=oval)
        self.assertEqual(result['detected'], 94)
        self.assertEqual(result['missing'], [0,5,6,7,8,99])
        self.assertEqual(result['pins'][-1]['x2'], 512)
        self.assertEqual(result['pins'][-1]['x1'], 382)

    def test_unreliable_motion(self):
        good = [(250, 220)]
        for positions, message in (
            ([None] + good*10, 'anchor'),
            ([(100, 220)], 'outside'),
            (good*12 + [None]*4, '80%'),
            (good*10 + [None]*5 + good*10, 'lost'),
            (good*20 + [None]*5, 'lost'),
            (good*4 + [None] + [(296, 221)]*5, 'jumps'),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                fake_path(positions)

    def test_invalid_args_before_detection(self):
        with patch('mouth_suggest._observe') as detect:
            for frames, anchor in [(0,0), (176,0), (True,0), (1,True), (2,-1), (2,2), (1,.5)]:
                with self.assertRaises(ValueError):
                    suggest_path(P, P, OVAL, anchor, frames)
            for oval in [None, {}, dict(OVAL,x1=True), dict(OVAL,x1=float('nan')),
                         dict(OVAL,x2=513), dict(OVAL,y2=187), dict(OVAL,x2='256')]:
                with self.assertRaises(ValueError):
                    suggest_path(P, P, oval, 0, 1)
            detect.assert_not_called()

    def test_cpu_confidence_and_padding(self):
        cv, cap, detector = mock_cv()
        detector.detect.side_effect = [(1, [detection()])]*8 + [(1, [detection(.80)]), (0, None)]
        with patch.dict(sys.modules, cv2=cv):
            result = suggest_path(P, P, OVAL, 0, 10)
        self.assertEqual(result['missing'], [8, 9])
        self.assertEqual(result['detected'], 8)
        self.assertEqual(cap.read.call_count, 10)
        self.assertEqual(cv.FaceDetectorYN.create.call_args.args[-1], cv.dnn.DNN_TARGET_CPU)
        cap.release.assert_called_once()

    def test_ambiguous_frames_and_bad_previews(self):
        for issue in ('Multiple faces', '512', 'complete', '24 fps'):
            cv, cap, detector = mock_cv()
            if issue == 'Multiple faces':
                detector.detect.return_value = (2, [detection(.98), detection(.71)])
            if issue == '512':
                cap.read.return_value = (True, types.SimpleNamespace(shape=(704,1280,3)))
            if issue == 'complete':
                cap.read.return_value = (False, None)
            if issue == '24 fps':
                cap.get.return_value = 30
            with self.subTest(issue=issue), patch.dict(sys.modules, cv2=cv), self.assertRaisesRegex(ValueError, issue):
                suggest_path(P, P, OVAL, 0, 1)
            cap.release.assert_called_once()


if __name__ == '__main__':
    unittest.main()
