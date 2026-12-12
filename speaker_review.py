"""Read-only, short-shot speaker suggestions and optional audiovisual review.

Paths and optional models come from the studio's local allowlist. A trajectory
belongs to one comparison request only. Never accept one from the browser.
"""
import json
import math
from pathlib import Path
import subprocess

import numpy as np


FPS = 25
RATE = 16000
MAX_SECONDS = 7.292  # longest lip window, 175 frames at 24 fps, rounded to milliseconds
FORMATS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav'


def _result(reason, point=None, side=None, coverage=0., score=None, visual_checks=None):
    return dict(point=point, side=side, coverage=round(float(coverage), 3),
                reason=reason, score=score, visual_checks=visual_checks or [])


def _run(args):
    try:
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=40,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Could not decode this local passage. Check FFmpeg and the media.') from exc


def _input(path, start):
    return ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', '-filter_threads', '2',
            '-protocol_whitelist', 'file', '-format_whitelist', FORMATS,
            '-ss', f'{start:.8f}', '-i', str(path)]


def _audio(path, start, duration, count):
    # Preserve a delayed soundtrack and gaps relative to the selection, including
    # at time zero. An external WAV starts at its own zero on every comparison.
    raw = _run(_input(path, start) + ['-map', '0:a:0', '-vn', '-t', f'{duration:.8f}',
               '-af', 'aresample=16000:async=1:first_pts=0:min_hard_comp=0.005',
               '-ac', '1', '-ar', str(RATE), '-f', 'f32le', '-'])
    sound = np.frombuffer(raw, '<f4')
    size = count * (RATE // FPS)
    if not len(sound) or len(sound) < size - RATE // FPS or not np.isfinite(sound).all():
        raise ValueError('The soundtrack does not cover this selection.')
    return np.pad(np.clip(sound[:size], -1, 1), (0, max(0, size - len(sound))))


def _video(path, start, duration, count):
    raw = _run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist', FORMATS,
                '-select_streams', 'V:0', '-show_entries',
                'stream=width,height,sample_aspect_ratio:stream_side_data=rotation',
                '-of', 'json', str(path)])
    streams = json.loads(raw).get('streams', [])
    if not streams:
        raise ValueError('Open a video with a visible face.')
    info = streams[0]
    w, h = info.get('width', 0), info.get('height', 0)
    if not (16 <= w <= 16384 and 16 <= h <= 16384):
        raise ValueError('Unsupported video dimensions.')
    sar = info.get('sample_aspect_ratio') or '1:1'
    if sar not in ('N/A', '0:1'):
        a, b = map(int, sar.split(':'))
        if min(a, b) <= 0:
            raise ValueError('Invalid video sample aspect ratio.')
        w *= a / b
    if any(int(s.get('rotation', 0)) % 180 for s in info.get('side_data_list', [])):
        w, h = h, w
    w, h = (round(x * 320 / max(w, h)) * 2 for x in (w, h))
    if min(w, h) < 64:
        raise ValueError('Unsupported video aspect ratio.')
    vf = f'fps=25:start_time=0,scale={w}:{h}:flags=area'
    data = _run(_input(path, start) + ['-map', '0:V:0', '-an', '-t', f'{duration:.8f}',
                '-vf', vf, '-frames:v', str(count), '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'])
    frames = np.frombuffer(data, 'u1').reshape(-1, h, w, 3)
    if not len(frames) or len(frames) < count - 1:
        raise ValueError('The video ends before this selection. Shorten it and try again.')
    # A one-frame discrepancy is possible when a 24 fps repair ends on a 25 fps boundary.
    if len(frames) < count:
        frames = np.concatenate((frames, frames[-1:]))
    return frames


def _cut(cv, frames):
    """Cheap hard-cut veto even when a user skipped the full source scan."""
    small = np.array([cv.resize(f, (32, 18), interpolation=cv.INTER_AREA) for f in frames], 'f')
    small = small.reshape(len(frames), -1)
    changes = np.abs(np.diff(small, axis=0)).mean(axis=1)
    for i in np.flatnonzero(changes >= 25) + 1:
        before, after = small[max(0, i-4):i], small[i:i+4]
        if min(len(before), len(after)) < 2:
            continue
        peak = changes[i-1]
        if peak < 2 * np.median(changes[max(0, i-5):i+4]):
            continue
        # A brief flash has similar pictures on either side of the bright frames.
        between = np.abs(before[:, None] - after[None, :]).mean(axis=2)
        if between.min() >= max(14, peak*.25):
            return True
    return False


def _center(row):
    return row[:2] + row[2:4] * .5


def _follow(cv, frames, model, point):
    """Follow a clicked face or one/two stable horizontal tracks. Never fill a long gap."""
    h, w = frames.shape[1:3]
    det = cv.FaceDetectorYN.create(str(model), '', (w, h), .60, .30, 2000,
                                  cv.dnn.DNN_BACKEND_OPENCV, cv.dnn.DNN_TARGET_CPU)
    tracks = []
    last = []
    indices = range(0, len(frames), 2)
    for i in indices:
        rows = det.detect(frames[i])[1]
        rows = [] if rows is None else [r for r in rows if np.isfinite(r).all() and r[3] >= 32]
        if point is not None:
            if i == 0:
                x, y = point[0] * w, point[1] * h
                rows = [r for r in rows if r[0] <= x <= r[0]+r[2] and r[1] <= y <= r[1]+r[3]]
            else:
                rows = [r for r in rows if math.dist(_center(r), _center(last[0])) < .45 * last[0][3]]
            if len(rows) > 1:
                return None, 0., 'Two faces overlap the target. Choose a clearer passage.'
        else:
            rows.sort(key=lambda r: _center(r)[0])
            if len(rows) > (len(last) if i else 2):
                return None, 0., 'Extra faces appeared. Pick one face manually.'
        if not i and not rows:
            return None, 0., 'No face at the first frame or selected point. Check the target.'
        if not i:
            tracks = [[] for _ in rows]
        if len(rows) != len(tracks) or any(
                r[14] < .70 or r[3] < 44 or math.dist(r[10:12], r[12:14]) < 4 or
                not (0 <= r[10] < w and 0 <= r[12] < w and 0 <= r[11] < h and 0 <= r[13] < h)
                for r in rows):
            if not i or i - tracks[0][-1][0] > 4:
                return None, 0., 'Unclear face or long gap. Use a clearer first frame and a shorter shot.'
            continue
        if any(math.dist(_center(a), _center(b)) > .45*a[3] or
               not .65 < b[3]/a[3] < 1.4 for a, b in zip(last, rows)):
            return None, 0., 'Face position changed abruptly. Stay within one shot.'
        for track, row in zip(tracks, rows):
            track.append((i, row))
        last = rows
    coverage = len(tracks[0]) / len(indices)
    if coverage < .80:
        return None, coverage, 'Faces visible in fewer than 80% of sampled frames.'
    return tracks, coverage, ''


def _smooth_track(hits, n, radius):
    data = np.stack([np.interp(np.arange(n), hits[:, 0], v) for v in hits.T[1:]], axis=1)
    padded = np.pad(data, ((radius, radius), (0, 0)), mode='edge')
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, 2*radius+1, axis=0), axis=-1)


def _boxes(track, n):
    hits = np.array([(i, *_center(r), max(r[2:4])) for i, r in track])
    return _smooth_track(hits, n, 5)


def _mouth_patch(cv, frame, x, y, height):
    # Normalize face height to 128 px, with the original mouth at (32, 16).
    k = height / 128
    matrix = np.array([[k, 0, x-32*k], [0, k, y-16*k]])
    return cv.warpAffine(frame, matrix, (64, 68), flags=cv.WARP_INVERSE_MAP | cv.INTER_LINEAR)


def _visual_reference(cv, frames, track):
    # Keep only small local patches for the duration of this comparison request.
    hits = np.array([(i, *((r[10:12]+r[12:14])*.5), r[3]) for i, r in track])
    anchors = _smooth_track(hits, len(frames), 2)
    return [(p, _mouth_patch(cv, frame, *p)) for p, frame in zip(anchors, frames)]


def _visual_checks(cv, frames, reference):
    """Seek points for human inspection only. A changed mouth can be the desired result."""
    h, w = frames.shape[1:3]
    candidates = {}
    for i, (frame, ((x, y, height), original)) in enumerate(zip(frames, reference)):
        if min(x, w-x) < height/4 or y < height/8 or y+.15*height >= h:
            continue
        current = _mouth_patch(cv, frame, x, y, height)
        diff = cv.absdiff(original, current).mean(axis=2)
        mouth = diff[10:34, 16:48].mean()
        # Discount changes shared by the cheeks, e.g. exposure or re-encoding.
        cheeks = (diff[:40, :8].mean() + diff[:40, -8:].mean()) / 2
        if mouth - cheeks < 8:
            continue
        # The lower band is a proxy for the jaw. Do not flag an offscreen chin.
        static = y+height*52/128 < h and diff[44:, 14:50].mean() < mouth/3
        candidates[i] = (mouth-cheeks, float(x/w), float(y/h), bool(static))

    checks = []

    def separated(i):
        return all(abs(i/FPS - c['time']) >= .25 for c in checks)

    for i in sorted(candidates, key=lambda j: -candidates[j][0]):
        if not separated(i):
            continue
        # Show the onset when the preceding frame is almost as informative.
        if i-1 in candidates and candidates[i-1][0] >= .95*candidates[i][0] and separated(i-1):
            i -= 1
        _, x, y, static = candidates[i]
        checks.append(dict(time=i/FPS, x=x, y=y, jaw_static=static))
        if len(checks) == 3:
            break
    return checks


def _crop(cv, frames, boxes):
    out = np.empty((len(frames), 224, 224, 3), 'u1')
    for im, frame, (x, y, size) in zip(out, frames, boxes):
        k = 224 / (1.4 * size)
        matrix = np.array([[k, 0, 112 - x*k], [0, k, 112 - (y + .2*size)*k]])
        cv.warpAffine(frame, matrix, (224, 224), dst=im, borderValue=(110, 110, 110))
    return out


def _activity(cv, frames, track):
    """Residual mouth flow after compensating nose and cheek motion on each pair."""
    y, x = np.ogrid[-56:40, -48:48]
    mouth = (x/21)**2 + (y/12)**2 < 1
    control = (abs(x) < 30) & (y > -32) & (y < 14) & ((x/24)**2 + (y/15)**2 > 1)
    grid = np.stack(np.meshgrid(np.arange(96), np.arange(96)), axis=2).astype('f')
    ref = grid[control][::5].copy()
    values = []
    prev, previous_index = None, -1
    for i, r in track:
        center = (r[10:12] + r[12:14]) * .5
        dx, dy = r[6:8] - r[4:6]
        mat = cv.getRotationMatrix2D(tuple(center), math.degrees(math.atan2(dy, dx)), 125./r[3])
        mat[:, 2] += np.array([48, 56]) - center
        patch = cv.warpAffine(frames[i], mat, (96, 96), borderMode=cv.BORDER_REFLECT_101)
        patch = cv.normalize(cv.cvtColor(patch, cv.COLOR_BGR2GRAY), None, 10, 245, cv.NORM_MINMAX)
        if prev is not None and i == previous_index + 2:
            flow = cv.calcOpticalFlowFarneback(prev, patch, None, .5, 3, 13, 3, 5, 1.1, 0)
            model, _ = cv.estimateAffinePartial2D(ref, ref + flow[control][::5], method=cv.LMEDS)
            if model is not None:
                residual = np.linalg.norm(grid + flow - cv.transform(grid, model), axis=2)
                values.append(max(0., np.percentile(residual[mouth], 80) -
                                  .7*np.percentile(residual[control], 75)))
        prev, previous_index = patch, i
    return float(np.percentile(values, 65)) if len(values) >= 5 else 0.


def _choose(activity, scores):
    """Weak motion, two competing mouths or contradictory evidence require a click."""
    winner = int(np.argmax(activity))
    high = activity[winner]
    if len(activity) == 1:
        return 0 if high >= .65 or (high >= .30 and scores[0] and scores[0]['valid']) else None
    low = activity[1 - winner]
    if high < .40 or (high + .1)/(low + .1) < 1.75 or low >= .85:
        return None
    best, other = scores[winner], scores[1 - winner]
    if other and other['valid']:
        if not best['valid'] or best['confidence'] - other['confidence'] < 1.5:
            return None
    if high >= .65 and (high + .1)/(low + .1) >= 3:
        return winner
    if best and best['valid'] and best['confidence'] - (other['confidence'] or 0.) >= 1.5:
        return winner
    return None


def _scorer(model):
    if model is None or hasattr(model, 'score'):
        return model
    if not Path(model).is_file():
        return None
    if __package__:
        from .sync_score import Scorer
    else:
        from sync_score import Scorer
    return Scorer(model)


def _speech(samples):
    if __package__:
        from .scene_scan import _silero
    else:
        from scene_scan import _silero
    return _silero(samples)


def review(path, start, end, mode, yunet_path, model_path, point=None, audio_path=None,
           *, trajectory=None):
    """Suggest a target or review a manual one. Nothing is written to the source.

    To compare full-frame repairs pass a fresh dict on the original, then the
    same dict for each candidate with the same duration, audio and framing.
    """
    if (mode not in ('dialogue', 'singing', 'animation') or
            not all(type(v) in (float, int) and 0 <= v <= 100000 for v in (start, end)) or
            not 0 < end-start <= MAX_SECONDS + 1e-8):
        raise ValueError('Select one shot of up to seven seconds.')
    if point is not None:
        if (not isinstance(point, (list, tuple)) or len(point) != 2 or
                not all(type(v) in (float, int) and 0 <= v <= 1 for v in point)):
            raise ValueError('Choose a point inside the video.')
        point = list(point)
    cached = trajectory if trajectory is not None else {}
    reuse = bool(cached)
    if not reuse:
        cached['failed'] = True
    elif cached.get('failed') or cached.get('mode') != mode:
        return _result('No usable source trajectory. Review the original selection first.')
    if mode == 'animation' or (mode == 'singing' and point is None):
        return _result('Select the face manually for this mode.', point, 'manual' if point else None)
    if not reuse and (not yunet_path or not Path(yunet_path).is_file()):
        return _result('Local YuNet model missing. Select and track a face manually.')
    duration = end - start
    count = max(1, round(duration * FPS))
    if reuse:
        if abs(duration - cached['duration']) > .042 + 1e-8 or (point and point != cached['point']):
            return _result('Use the same duration and selected face for all comparisons.')
        count = len(cached['boxes'])
    try:
        import cv2 as cv
    except ImportError:
        return _result('OpenCV is required to review a face.')
    if not hasattr(cv, 'FaceDetectorYN'):
        return _result('This build of OpenCV lacks YuNet. Select and track a face manually.')
    try:
        sound_duration = cached['duration'] if audio_path and reuse else duration
        # A repair preview may have an offset conditioning track or padded tail.
        # Keep the original file's presentation timestamps for the whole group.
        sound = (cached['original_sound'] if reuse and audio_path is None
                 else _audio(audio_path or path, 0 if audio_path else start, sound_duration, count))
        if np.max(np.abs(sound)) < .001 or np.mean(sound**2) < 1e-7:
            return _result('No clear audio in this passage.')
        speech = _speech(sound) if not reuse and point is None else None
        if speech == []:
            return _result('No clear speech. Choose a dialogue passage or select the face manually.')
        frames = _video(path, start, duration, count)
        h, w = frames.shape[1:3]
        if reuse and (w, h) != cached['shape']:
            return _result('Video framing differs from the original selection.')
        if _cut(cv, frames):
            return _result('Possible cut in this passage. Select one continuous shot.')
        scorer = _scorer(model_path)
        radius = 8 if count < 38 else 12

        def measure(boxes):
            if scorer is None:
                return None
            return scorer.score(_crop(cv, frames, boxes), sound, radius=radius)

        if reuse:
            return _result('Using the original face trajectory.', cached['point'].copy(), cached['side'],
                           cached['coverage'], measure(cached['boxes']),
                           _visual_checks(cv, frames, cached['visual']))
        tracks, coverage, reason = _follow(cv, frames, yunet_path, point)
        if not tracks:
            return _result(reason, coverage=coverage)
        boxes = [_boxes(t, count) for t in tracks]
        scores = [measure(b) for b in boxes]
        if point is not None:
            idx, side = 0, 'manual'
        else:
            idx = _choose([_activity(cv, frames, t) for t in tracks], scores)
            if idx is None:
                return _result('Unclear mouth activity or competing faces. Select a face manually.',
                               coverage=coverage)
            side = 'single' if len(tracks) == 1 else ('left', 'right')[idx]
            point = np.clip(_center(tracks[idx][0][1]) / [w, h], 0, 1).tolist()
        if trajectory is not None:
            cached['visual'] = _visual_reference(cv, frames, tracks[idx])
        cached.update(failed=False, duration=duration, mode=mode, shape=(w, h), boxes=boxes[idx], original_sound=sound,
                      point=point.copy(), side=side, coverage=coverage)
        reason = 'Review the selected face.' if side == 'manual' else 'Suggested face. Check before tracking.'
        if side != 'manual' and speech is None:
            reason += ' Speech detector unavailable.'
        if scorer is None:
            reason += ' Timing model unavailable.'
        return _result(reason, point, side, coverage, scores[idx])
    except cv.error:
        return _result('Could not review this face. Check the local YuNet model and selected frame.')
    except ValueError as exc:
        return _result(str(exc))
