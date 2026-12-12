"""Optional local SyncNet v2 analysis of one already tracked shot.

Based on J. S. Chung and A. Zisserman, Out of time, ACCV 2016.
Network adapted from https://github.com/joonson/syncnet_python/blob/master/SyncNetModel.py
Copyright (c) 2016-present Joon Son Chung. See LICENSE-SyncNet.md (MIT).
The model itself has separate terms at https://www.robots.ox.ac.uk/~vgg/software/lipsync/
No download, tracking, file decoding, global thread changes or audio edits here.
"""

from hashlib import sha256
from io import BytesIO
from pathlib import Path


_SHA256 = "961e8696f888fce4f3f3a6c3d5b3267cf5b343100b238e79b2659bff2c605442"
_SIZE = 54_573_114
_SAMPLES_PER_FRAME = 640  # 16 kHz / 25 fps


def _network(nn):
    # Module names and layer positions match the original state dictionary.
    def audio(cin, cout, kernel=3, padding=1):
        return (nn.Conv2d(cin, cout, kernel, padding=padding),
                nn.BatchNorm2d(cout), nn.ReLU(inplace=True))

    def visual(cin, cout, kernel=(1, 3, 3), padding=(0, 1, 1), stride=1):
        return (nn.Conv3d(cin, cout, kernel, stride=stride, padding=padding),
                nn.BatchNorm3d(cout), nn.ReLU(inplace=True))

    def projection():
        return nn.Sequential(nn.Linear(512, 512), nn.BatchNorm1d(512),
                             nn.ReLU(), nn.Linear(512, 1024))

    model = nn.Module()
    model.netcnnaud = nn.Sequential(
        *audio(1, 64), nn.Identity(),
        *audio(64, 192), nn.MaxPool2d(3, (1, 2)),
        *audio(192, 384), *audio(384, 256),
        *audio(256, 256), nn.MaxPool2d(3, 2),
        *audio(256, 512, (5, 4), 0),
    )
    model.netcnnlip = nn.Sequential(
        *visual(3, 96, (5, 7, 7), 0, (1, 2, 2)),
        nn.MaxPool3d((1, 3, 3), (1, 2, 2)),
        *visual(96, 256, (1, 5, 5), stride=(1, 2, 2)),
        nn.MaxPool3d((1, 3, 3), (1, 2, 2), (0, 1, 1)),
        *visual(256, 256), *visual(256, 256),
        *visual(256, 256), nn.MaxPool3d((1, 3, 3), (1, 2, 2)),
        *visual(256, 512, (1, 6, 6), 0),
    )
    model.netfcaud = projection()
    model.netfclip = projection()
    return model


def _load(path):
    if path is None or not Path(path).is_file():
        raise ValueError("Optional SyncNet v2 model not found.")
    # Load exactly the verified bytes, even if another process replaces the file.
    with Path(path).open("rb") as stream:
        data = stream.read(_SIZE + 1)
    if len(data) != _SIZE or sha256(data).hexdigest() != _SHA256:
        raise ValueError("Unexpected SyncNet v2 model. Check the original file and SHA-256.")
    import torch

    weights = torch.load(BytesIO(data), map_location="cpu", weights_only=True)
    # Construct shapes only. Avoid consuming the host application's random state.
    with torch.device("meta"):
        model = _network(torch.nn)
    model.load_state_dict(weights, strict=True, assign=True)
    return model.eval()


def _mfcc(samples):
    """16 kHz MFCCs matching python_speech_features 0.6 defaults for int16 PCM."""
    import numpy as np

    # The reference model expects PCM amplitude, a rectangular 25 ms window,
    # 10 ms hop, and the final partial window padded on the right.
    pcm = np.clip(np.rint(samples.astype(np.float64) * 32768), -32768, 32767)
    pcm[1:] -= .97 * pcm[:-1]
    padded = np.pad(pcm, (0, (400 - len(pcm)) % 160))
    windows = np.lib.stride_tricks.sliding_window_view(padded, 400)[::160]
    power = np.abs(np.fft.rfft(windows, n=512)) ** 2 / 512

    # 26 triangular filters with edges uniformly spaced on the mel scale.
    edges = np.linspace(0, np.log10(1 + 8000 / 700), 28)
    bins = np.floor(513 * 700 * (10 ** edges - 1) / 16000)[:, None]
    left, middle, right = bins[:-2], bins[1:-1], bins[2:]
    freq = np.arange(257)
    filters = np.minimum((freq - left) / (middle - left), (right - freq) / (right - middle))
    bands = power @ np.maximum(filters, 0).T
    # Orthonormal DCT-II with lifter 22. Replace coefficient 0 by log energy.
    k = np.arange(1, 13)
    basis = np.cos(np.pi / 26 * (np.arange(26)[:, None] + .5) * k) / np.sqrt(13)
    eps = np.finfo(float).eps
    features = np.log(np.where(bands > 0, bands, eps)) @ basis
    features *= 1 + 11 * np.sin(np.pi * k / 22)
    energy = power.sum(axis=1)
    return np.column_stack((np.log(np.where(energy > 0, energy, eps)), features))


def _distances(model, frames, samples, radius):
    import numpy as np
    import torch

    # Every candidate sees the same visual windows. Exclude both edges rather
    # than scoring audio padding. Only infer the central five-frame windows.
    with torch.inference_mode():
        coeff = torch.from_numpy(_mfcc(samples).T.copy()).float()
        sound = coeff.unfold(1, 20, 4).transpose(0, 1).unsqueeze(1)
        n = min(len(frames) - 5, len(sound))
        if n <= 2 * radius + 8:
            raise ValueError("The selection is too short to check both halves.")
        audio = model.netfcaud(model.netcnnaud(sound[:n].contiguous()).flatten(1)).numpy()
        center = frames[radius:n - radius + 4]
        pixels = torch.from_numpy(center.copy()).permute(3, 0, 1, 2)
        windows = pixels.unfold(1, 5, 1).permute(1, 0, 4, 2, 3)
        rows = []
        for batch in windows.split(12):
            features = model.netcnnlip(batch.contiguous().float()).flatten(1)
            rows.append(model.netfclip(features).numpy())
    video = np.concatenate(rows)
    indices = np.arange(len(video))[:, None] + np.arange(2 * radius + 1)
    return np.linalg.norm(video[:, None] - audio[indices], axis=2)


def _empty(reason):
    return dict(valid=False, correction_ms=None, confidence=None, distance=None, reason=reason)


def _measure(distances):
    """Heuristic gates from the short-shot trials. Confidence is not a probability."""
    import numpy as np

    if not np.isfinite(distances).all():
        return _empty("Could not measure a finite sync distance.")
    means = distances.mean(axis=0)
    radius = len(means) // 2
    best = int(means.argmin())
    confidence = float(np.median(means) - means[best])
    # Compare against a competing minimum at least 120 ms away. A clip must
    # also agree with each half within 80 ms. Keep off the search boundary.
    rival = means[np.abs(np.arange(len(means)) - best) >= 3].min()
    halves = np.array_split(distances, 2)
    if abs(best - radius) >= min(radius, 11):
        reason = "The best match is at or near the search limit."
    elif confidence < 3 or rival - means[best] < 1.5:
        reason = "No distinct match between voice and face."
    elif any(abs(int(part.mean(axis=0).argmin()) - best) > 2 for part in halves):
        reason = "The two halves disagree on timing."
    else:
        reason = ""
    return dict(valid=not reason, correction_ms=None if reason else (radius - best) * 40,
                confidence=round(confidence, 3), distance=round(float(means[radius]), 3),
                reason=reason)


class Scorer:
    """Create one per request, reuse sequentially, then discard with the request.

    Loads lazily on CPU. Keep the whole batch off the server event loop.
    No global cache of models, clips, audio or user paths.
    """

    def __init__(self, model_path):
        self._path = model_path
        self._model = None
        self._error = None

    def score(self, frames, samples, radius=12):
        """Return a suggestion for the sound. A positive correction delays audio."""
        if self._error:
            return _empty(self._error)
        if self._path is None:
            return _empty("Optional SyncNet v2 model not found.")
        try:
            import numpy as np

            if type(radius) is not int or not 4 <= radius <= 15:
                return _empty("Use a search radius of 4 to 15 frames.")
            if (not isinstance(frames, np.ndarray) or frames.dtype != np.uint8
                    or frames.shape[1:] != (224, 224, 3)):
                return _empty("Expected 224 x 224 BGR frames at 25 fps.")
            if not 2 * radius + 14 <= len(frames) <= 375:
                return _empty(f"Select {2 * radius + 14} to 375 frames at 25 fps.")
            if (not isinstance(samples, np.ndarray) or samples.ndim != 1
                    or samples.dtype.kind != "f"
                    or abs(len(samples) - len(frames) * _SAMPLES_PER_FRAME) > _SAMPLES_PER_FRAME):
                return _empty("Expected matching mono audio at 16 kHz.")
            if not np.isfinite(samples).all() or np.max(np.abs(samples)) > 1:
                return _empty("Audio samples must be finite and normalized to [-1, 1].")
            if samples.std(dtype=np.float64) < 1e-4:
                return _empty("Audio is silent or too quiet to assess.")
            if all(np.array_equal(frame, frames[0]) for frame in frames[1:]):
                return _empty("The face crop is frozen.")
            if self._model is None:
                self._model = _load(self._path)
            return _measure(_distances(self._model, frames, samples, radius))
        except ImportError:
            self._error = "Sync analysis requires NumPy and PyTorch."
        except (OSError, RuntimeError, TypeError):
            self._error = "Could not read or run SyncNet v2 on CPU. Check the model and PyTorch."
        except ValueError as exc:
            if self._model is None:
                self._error = str(exc)
            return _empty(str(exc))
        return _empty(self._error)


def score(frames, samples, model_path, radius=12):
    """Score one uint8 BGR (N,224,224,3) shot and mono float PCM in [-1,1].

    Input is 25 fps / 16 kHz, with no speed adjustment. Distance is the mean
    at zero shift. A rejected curve can retain numeric diagnostics, but never
    supplies a correction. For a batch reuse Scorer(model_path) instead.
    """
    return Scorer(model_path).score(frames, samples, radius)
