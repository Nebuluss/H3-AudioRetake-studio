"""No model, external files, torch import, or media required."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import sync_score

try:
    import numpy as np
except ImportError:
    np = None


class LocalModelTests(unittest.TestCase):
    def test_optional_model_missing(self):
        result = sync_score.score(None, None, None)
        self.assertEqual(result, dict(valid=False, confidence=None, correction_ms=None,
                                      distance=None, reason="Optional SyncNet v2 model not found."))
        json.dumps(result, allow_nan=False)

    def test_wrong_hash_never_reaches_torch(self):
        path = Path(__file__)
        torch = Mock()
        with patch.dict(sys.modules, torch=torch), patch.object(sync_score, "_SIZE", path.stat().st_size):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                sync_score._load(path)
        torch.load.assert_not_called()


@unittest.skipIf(np is None, "optional NumPy not installed")
class SyncScoreTests(unittest.TestCase):
    @staticmethod
    def curve(shift=0):
        distances = np.full((20, 25), 12.)
        distances[:, 12 + shift] = 4.
        return distances

    def test_distance_is_at_zero_and_correction_moves_sound(self):
        for lag in (-3, 0, 3):
            result = sync_score._measure(self.curve(lag))
            self.assertEqual(result, dict(valid=True, correction_ms=-40 * lag, confidence=8.,
                                          distance=12. if lag else 4., reason=""))
            json.dumps(result, allow_nan=False)

    def test_ambiguous_measurements_retain_diagnostics_only(self):
        weak = self.curve()
        weak[:, 12] = 9.5
        rival = self.curve()
        rival[:, 15] = 5.
        disagree = self.curve()
        disagree[10:] = self.curve(5)[10:]
        disagree[:10, 12] = 0.
        for curve in (self.curve(-12), self.curve(11), weak, rival, disagree):
            result = sync_score._measure(curve)
            self.assertFalse(result["valid"])
            self.assertIsNone(result["correction_ms"])
            self.assertTrue(result["reason"])
            self.assertIsInstance(result["distance"], float)
            self.assertIsInstance(result["confidence"], float)
        self.assertIn("halves", sync_score._measure(disagree)["reason"])

    def test_mfcc_matches_reference_cepstra_and_partial_window(self):
        # Fixed test vector generated with python_speech_features 0.6 on 16 kHz PCM.
        pcm = ((np.arange(955) * 293) % 509 - 254).astype(np.int16)
        mfcc = sync_score._mfcc(pcm.astype(np.float32) / 32768.)
        self.assertEqual(mfcc.shape, (5, 13))
        np.testing.assert_allclose(mfcc[[0, -1]][:, [0, 1, 5, 12]],
                                   [[16.32482317, -42.97705693, -24.37814770, 8.95539754],
                                    [16.08343044, -36.27286983, -21.99615199, 2.17502406]], atol=1e-7)
        self.assertTrue(np.isfinite(sync_score._mfcc(np.zeros(955))).all())

    def test_invalid_inputs_before_model_load(self):
        frames = np.zeros((38, 224, 224, 3), dtype=np.uint8)
        frames[1] = 1
        samples = np.linspace(-.2, .2, 38 * 640, dtype=np.float32)
        with patch.object(sync_score, "_load") as load:
            for pixels, audio, radius in [
                (frames, samples, True), (frames, samples, 2),
                (frames[:-1], samples, 12), (frames[:, :-1], samples, 12),
                (frames, samples[:-641], 12), (frames, samples[:, None], 12),
                (frames, np.zeros_like(samples), 12), (frames, np.ones_like(samples), 12),
                (frames, np.full_like(samples, np.nan), 12), (frames, 10 * samples, 12),
                (np.zeros_like(frames), samples, 12),
            ]:
                result = sync_score.score(pixels, audio, __file__, radius)
                self.assertFalse(result["valid"])
                self.assertIsNone(result["correction_ms"])
                json.dumps(result, allow_nan=False)
            load.assert_not_called()

    def test_lazy_model_reuse_is_scoped_to_batch(self):
        frames = np.zeros((38, 224, 224, 3), dtype=np.uint8)
        frames[1] = 1
        samples = np.linspace(-.2, .2, 38 * 640, dtype=np.float32)
        with patch.object(sync_score, "_load") as load, patch.object(
            sync_score, "_distances", return_value=self.curve(1)
        ) as distances:
            batch = sync_score.Scorer(__file__)
            load.assert_not_called()
            for _ in range(2):
                self.assertEqual(batch.score(frames, samples)["correction_ms"], -40)
            load.assert_called_once_with(__file__)
            self.assertEqual(distances.call_count, 2)
            self.assertTrue(sync_score.score(frames, samples, __file__)["valid"])
            self.assertEqual(load.call_count, 2)
