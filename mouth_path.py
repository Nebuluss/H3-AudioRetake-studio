"""One oval per frame in the 512 x 512 tracked face crop."""
import json
import math


def boxes_for_clip(keyframes, frames):
    if not isinstance(keyframes, str) or len(keyframes) > 65536 or not 1 <= frames <= 362:
        raise ValueError("Invalid mouth path size.")
    keys = json.loads(keyframes)
    if not isinstance(keys, list) or not 1 <= len(keys) <= frames:
        raise ValueError("Supply at least one mouth keyframe, at most one per frame.")
    points = []
    for key in keys:
        at = key.get("frame") if isinstance(key, dict) else None
        if type(at) is not int or not 0 <= at < frames or (points and at <= points[-1][0]):
            raise ValueError("Mouth keyframes must be sorted, unique and inside the clip.")
        box = [key.get(k) for k in ("x1", "y1", "x2", "y2")]
        if not all(type(v) in (float, int) and 0 <= v <= 512 and math.isfinite(v) for v in box):
            raise ValueError("Invalid mouth coordinates.")
        if box[2] - box[0] < 1 or box[3] - box[1] < 1:
            raise ValueError("Invalid mouth size.")
        points.append((at, box))

    # Hold the outside keys, including on end padding. Match the preview in sync.js.
    right = 0
    for frame in range(frames):
        while right < len(points) and points[right][0] < frame:
            right += 1
        if right == 0 or right == len(points):
            yield points[0 if right == 0 else -1][1]
        else:
            a, start = points[right - 1]
            b, end = points[right]
            weight = (frame - a) / (b - a)
            yield [x + (y - x) * weight for x, y in zip(start, end)]


class AudioRetakeMouthPath:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "keyframes": ("STRING", {"default": "[]", "multiline": True}),
            "frames": ("INT", {"default": 56, "min": 1, "max": 362}),
            "softness": ("INT", {"default": 14, "min": 0, "max": 64}),
        }}

    RETURN_TYPES = ("MASK",)
    FUNCTION = "build"
    CATEGORY = "Audio Retake Studio"

    def build(self, keyframes, frames, softness):
        import cv2
        import numpy as np
        import torch
        if type(softness) is not int or not 0 <= softness <= 64:
            raise ValueError("Invalid mask softness.")
        boxes = list(boxes_for_clip(keyframes, frames))
        masks = np.empty((frames, 512, 512), dtype=np.float32)
        for i, (x1, y1, x2, y2) in enumerate(boxes):
            if i and boxes[i] == boxes[i - 1]:
                masks[i] = masks[i - 1]
                continue
            plane = np.zeros((512, 512), dtype=np.uint8)
            # Fixed-point coordinates preserve subpixel motion between adjacent drawings.
            center = (round(8*(x1+x2)), round(8*(y1+y2)))
            axes = (round(8*(x2-x1)), round(8*(y2-y1)))
            cv2.ellipse(plane, center, axes, 0, 0, 360, 255, -1, cv2.LINE_AA, shift=4)
            masks[i] = plane.astype(np.float32) / 255
            if softness:
                cv2.GaussianBlur(masks[i], (0, 0), softness, dst=masks[i], borderType=cv2.BORDER_CONSTANT)
        return (torch.from_numpy(masks),)
