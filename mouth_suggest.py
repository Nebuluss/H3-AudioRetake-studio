"""Optional local YuNet suggestions on the chosen speaker's 512px crop.

Two corners estimate translation only. They cannot measure lip sync, mouth
opening or identity. The caller validates local paths and supplies the real
preview frame count at 24 fps, excluding any H3 tail padding.
"""
import math
from pathlib import Path
from statistics import median


def _bounds(oval):
    keys = ('x1', 'y1', 'x2', 'y2')
    if not isinstance(oval, dict) or not all(
        type(oval.get(k)) in (int, float) and 0 <= oval[k] <= 512 for k in keys
    ):
        raise ValueError('Draw a mouth oval inside the tracked face preview.')
    x1, x2 = sorted((oval['x1'], oval['x2']))
    y1, y2 = sorted((oval['y1'], oval['y2']))
    if min(x2 - x1, y2 - y1) < 8:
        raise ValueError('Draw a wider oval around the mouth.')
    return x1, y1, x2, y2


def _center(faces, frame):
    # Detect down to .70 to catch a possible second speaker. Only follow a
    # single face at .85 or higher. These are conservative preview heuristics.
    if faces is None or not len(faces):
        return None
    if len(faces) > 1:
        raise ValueError(f'Multiple faces in the crop at frame {frame}. Track one face or use manual pins.')
    face = faces[0]
    if len(face) < 15 or not .85 <= float(face[14]) <= 1:
        return None
    x, y, u, v = map(float, face[10:14])
    if not all(0 <= a < 512 for a in (x, y, u, v)) or math.hypot(u-x, v-y) < 8:
        return None
    return (x + u) / 2, (y + v) / 2


def _observe(video_path, model_path, frames):
    if not model_path.is_file():
        raise ValueError('Local YuNet model missing. Use manual mouth pins.')
    if not video_path.is_file():
        raise ValueError('Tracked preview missing. Track the speaker again.')
    try:
        import cv2
    except ImportError as exc:
        raise ValueError('OpenCV is required for mouth suggestions.') from exc
    if not hasattr(cv2, 'FaceDetectorYN'):
        raise ValueError('This OpenCV build does not provide YuNet. Use manual mouth pins.')
    try:
        # Keep a private detector per request. Never change ComfyUI's thread
        # count, acceleration settings or other jobs' detector thresholds.
        detector = cv2.FaceDetectorYN.create(
            str(model_path), '', (512, 512), .70, .3, 5000,
            cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU,
        )
        cap = cv2.VideoCapture(str(video_path))
        try:
            if not cap.isOpened() or not 23.99 <= cap.get(cv2.CAP_PROP_FPS) <= 24.01:
                raise ValueError('Track the speaker again to get a 24 fps preview.')
            centers = []
            for frame in range(frames):
                ok, image = cap.read()
                if not ok or image is None or image.shape[:2] != (512, 512):
                    raise ValueError('Expected a complete 512 x 512 face crop. Track the speaker again.')
                centers.append(_center(detector.detect(image)[1], frame))
            return centers
        finally:
            cap.release()
    except cv2.error as exc:
        raise ValueError('YuNet could not read the local model or preview. Use manual mouth pins.') from exc


def _smooth(centers):
    # Permit at most four consecutive missed frames (~167 ms) and 20% gaps
    # overall. Never bridge a jump larger than 24px in this stabilized crop.
    seen = [i for i, point in enumerate(centers) if point is not None]
    if 5 * len(seen) < 4 * len(centers):
        raise ValueError('YuNet found a clear mouth in fewer than 80% of frames. Use manual pins.')
    if max(b-a-1 for a, b in zip([-1]+seen, seen+[len(centers)])) > 4:
        raise ValueError('Mouth lost for more than four frames. Shorten the passage or use manual pins.')
    filled = list(centers)
    filled[:seen[0]] = [centers[seen[0]]] * seen[0]
    filled[seen[-1]+1:] = [centers[seen[-1]]] * (len(centers)-1-seen[-1])
    for a, b in zip(seen, seen[1:]):
        if math.dist(centers[a], centers[b]) > 24:
            raise ValueError(f'Mouth position jumps at frame {b}. Check the speaker and use manual pins.')
        for i in range(a+1, b):
            filled[i] = tuple(x + (y-x)*(i-a)/(b-a) for x, y in zip(centers[a], centers[b]))
    return [tuple(map(median, zip(*filled[max(0, i-2):i+3]))) for i in range(len(filled))]


def suggest_path(video_path: Path, model_path: Path, oval: dict, anchor: int, frames: int) -> dict:
    """Return editable, zero-based mouth pins. The anchor keeps its exact oval."""
    if type(frames) is not int or not 1 <= frames <= 175:
        raise ValueError('Expected 1 to 175 visible frames.')
    if type(anchor) is not int or not 0 <= anchor < frames:
        raise ValueError('The anchor must be inside the tracked preview.')
    x1, y1, x2, y2 = _bounds(oval)
    centers = _observe(video_path, model_path, frames)
    if centers[anchor] is None:
        raise ValueError('No clear face on the anchor frame. Choose a clearer frame and redraw the oval.')
    x, y = centers[anchor]
    if ((2*x-x1-x2)/(x2-x1))**2 + ((2*y-y1-y2)/(y2-y1))**2 > 1:
        raise ValueError('The detected mouth is outside the anchor oval. Check the speaker or use manual pins.')

    smooth = _smooth(centers)
    ax, ay = smooth[anchor]
    # One pin per quarter second, plus the exact anchor and last frame.
    # Limit the translation, never shrink the oval at the crop boundary.
    pins = []
    for frame in sorted(set(range(0, frames, 6)) | {anchor, frames-1}):
        x, y = smooth[frame]
        dx = max(-x1, min(512-x2, x-ax))
        dy = max(-y1, min(512-y2, y-ay))
        pins.append(dict(frame=frame, x1=x1+dx, y1=y1+dy, x2=x2+dx, y2=y2+dy))
    missing = [i for i, point in enumerate(centers) if point is None]
    return dict(pins=pins, detected=frames-len(missing), missing=missing)
