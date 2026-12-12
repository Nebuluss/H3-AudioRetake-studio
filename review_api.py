"""Local-only review. Do not expose server paths or accept model names from the page."""
import asyncio
import math
from pathlib import Path
import re
import subprocess
import threading
import uuid

from aiohttp import web

MODES = ('dialogue', 'singing', 'animation')
MAX_SOURCE = 512 * 1024**2
REVIEW_LOCK = threading.Lock()
UPLOAD_LOCK = asyncio.Lock()


def names(models):
    root = Path(models)
    return (root / 'opencv_face' / 'face_detection_yunet_2023mar.onnx',
            root / 'syncnet' / 'syncnet_v2.model')


def number(v, lo, hi):
    if type(v) not in (int, float) or not lo <= v <= hi or not math.isfinite(v):
        raise ValueError('Check the time range and speaker position.')
    return float(v)


def local_media(root, filename, pattern):
    if not isinstance(filename, str) or not re.fullmatch(pattern, filename, re.ASCII | re.I):
        raise ValueError('Invalid Studio file. Reopen the video and try again.')
    folder = Path(root).resolve() / 'AudioRepairStudio'
    file = (folder / filename).resolve()
    if file.parent != folder or not file.is_file():
        raise ValueError('A Studio file is missing. Load the source or render again.')
    return file


def analyse(args, inputs, outputs, models):
    mode = args.get('mode')
    if mode not in MODES:
        raise ValueError('Choose a review profile.')
    src = local_media(inputs, args.get('source'), r'source_[a-f0-9-]{32,40}\.(?:mp4|mov|m4v|webm|mkv|avi)')
    if src.stat().st_size > MAX_SOURCE:
        raise ValueError('Choose a video up to 512 MiB.')
    sound = None
    if args.get('audio') is not None:
        sound = local_media(inputs, args['audio'], r'review_[a-f0-9-]{32,40}\.wav')
        if sound.stat().st_size > 95000000:
            raise ValueError('Choose a shorter audio guide.')
    yn, model = names(models)
    if args.get('action') == 'scan':
        from .scene_scan import scan
        return {**scan(src, mode, sound), 'yunet': yn.is_file(), 'syncnet': model.is_file()}
    if args.get('action') != 'measure':
        raise ValueError('Choose scan or measure.')
    start = number(args.get('start'), 0, 100000)
    end = number(args.get('end'), start + .001, start + 7.292 + 1e-8)
    point = args.get('point')
    if point is not None:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError('Choose one face.')
        point = [number(v, 0, 1) for v in point]
    files = args.get('repairs', [])
    if not isinstance(files, list) or len(files) > 4:
        raise ValueError('Compare up to four variants.')
    candidates = [local_media(outputs, f, r'lip_repair_[0-9]+_?\.(?:mp4|webm)') for f in files]
    original = args.get('originalAudio', False)
    if not isinstance(original, bool) or (original and sound):
        raise ValueError('Choose a single comparison soundtrack.')
    if len(set(candidates)) != len(candidates) or (files and (not (sound or original) or not point)):
        raise ValueError('Compare distinct renders against one face and one audio segment.')
    lead = number(args.get('lead', 0), 0, .043)
    if mode == 'animation':
        return {'source': {'point': None, 'score': None, 'reason': 'Choose the animated character by hand.'}, 'repairs': []}
    from .speaker_review import review
    scorer = None
    if model.is_file():
        from .sync_score import Scorer
        scorer = Scorer(model)
    options = dict(mode=mode, yunet_path=yn if yn.is_file() else None,
                   model_path=scorer, audio_path=sound, point=point, trajectory={})
    ref = review(src, start, end, **options)
    results = []
    for path in candidates:
        try:
            results.append(review(path, lead, lead + (end - start), **options))
        except (ValueError, RuntimeError, subprocess.SubprocessError):
            results.append({'score': None, 'reason': 'Could not measure this variant. Check it by eye.'})
    return {'source': ref, 'repairs': results}


def guarded(*args):
    # The worker owns the lock, including after the browser stops waiting.
    if not REVIEW_LOCK.acquire(blocking=False):
        raise ValueError('Another analysis is finishing. Try again shortly.')
    try:
        return analyse(*args)
    finally:
        REVIEW_LOCK.release()


def check_video(path):
    result = subprocess.run(
        ['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist',
         'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi', '-select_streams', 'V:0',
         '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or b'video' not in result.stdout.splitlines():
        raise ValueError('Use a video file in MP4, MOV, WebM, MKV or AVI format.')


async def receive(request, inputs):
    """Stream larger videos without raising ComfyUI's global request limit."""
    ext = request.query.get('ext', '').lower()
    size = request.content_length
    if (ext not in ('mp4', 'mov', 'm4v', 'webm', 'mkv', 'avi') or
            not size or size > MAX_SOURCE or request.headers.get('Content-Encoding')):
        raise ValueError('Choose a local video up to 512 MiB.')
    folder = Path(inputs).resolve() / 'AudioRepairStudio'
    folder.mkdir(exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError('Use a local Studio input folder.')
    dest = folder / ('source_' + uuid.uuid4().hex + '.' + ext)
    temp = dest.with_suffix('.part')
    try:
        with temp.open('xb') as f:
            async for chunk in request.content.iter_chunked(1024 * 1024):
                if f.tell() + len(chunk) > size:
                    raise ValueError('Invalid upload length.')
                await asyncio.to_thread(f.write, chunk)
            if f.tell() != size:
                raise ValueError('Incomplete upload.')
        await asyncio.to_thread(check_video, temp)
        temp.rename(dest)
        return dest.name
    finally:
        temp.unlink(missing_ok=True)


def register(routes, require_local, paths):
    @routes.post('/audio-retake/api/source')
    async def upload(request):
        require_local(request, write=True)
        if UPLOAD_LOCK.locked():
            return web.json_response({'error': 'Another upload is running.'}, status=409)
        try:
            async with UPLOAD_LOCK:
                name = await asyncio.wait_for(receive(request, paths.get_input_directory()), timeout=240)
            return web.json_response({'name': name})
        except ValueError as exc:
            return web.json_response({'error': str(exc)}, status=400)
        except (OSError, asyncio.TimeoutError, subprocess.SubprocessError):
            return web.json_response({'error': 'Could not save or probe this video. Check FFmpeg and available storage.'}, status=400)

    @routes.post('/audio-retake/api/review')
    async def post(request):
        require_local(request, write=True)
        try:
            if (request.content_type != 'application/json' or request.headers.get('Content-Encoding')
                    or not 0 < (request.content_length or 0) <= 8192):
                raise ValueError('Invalid review request.')
            args = await request.json()
            if not isinstance(args, dict):
                raise ValueError('Invalid review request.')
            result = await asyncio.to_thread(guarded, args, paths.get_input_directory(),
                                             paths.get_output_directory(), paths.models_dir)
            return web.json_response(result)
        except ValueError as exc:
            return web.json_response({'error': str(exc)[:360]}, status=400)
        except (OSError, TypeError, ImportError, RuntimeError, subprocess.SubprocessError):
            return web.json_response({'error': 'Review unavailable. Check FFmpeg and local models, or use manual selection.'}, status=400)
