"""Exercise the local review handlers without starting ComfyUI or opening a port."""
import asyncio
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

import scene_scan
import speaker_review
import sync_score


# Use a private package for production relative imports without starting ComfyUI.
spec = spec_from_file_location(__name__ + '.review_api', Path(__file__).resolve().parents[1] / 'review_api.py')
api = module_from_spec(spec)
spec.loader.exec_module(api)

SOURCE = 'source_eb184dcc-e613-443a-b63e-4d9119bb7ef8.mp4'
GUIDE = 'review_' + 'b' * 32 + '.wav'
TAKES = ['lip_repair_00002_.mp4', 'lip_repair_00005.webm']
FFMPEG = shutil.which('ffmpeg') and shutil.which('ffprobe')


def upload(*chunks, ext='mp4', size=None, headers=None):
    async def stream(limit):
        for chunk in chunks:
            assert len(chunk) <= limit
            yield chunk
    return SimpleNamespace(query={'ext': ext}, headers=headers or {},
                           content_length=sum(map(len, chunks)) if size is None else size,
                           content=SimpleNamespace(iter_chunked=stream))


def request(body, size=128, mime='application/json'):
    return SimpleNamespace(content_type=mime, content_length=size, headers={},
                           json=AsyncMock(return_value=body))


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        modules = patch.dict(sys.modules, {__name__ + '.' + module.__name__: module
                              for module in (scene_scan, speaker_review, sync_score)})
        modules.start()
        self.addCleanup(modules.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roots = [Path(tmp.name).resolve() / name for name in ('input', 'output', 'models')]
        self.inputs, self.outputs, self.models = self.roots
        self.media = self.inputs / 'AudioRepairStudio'
        self.renders = self.outputs / 'AudioRepairStudio'
        self.media.mkdir(parents=True)
        self.renders.mkdir(parents=True)
        self.models.mkdir()
        (self.media / SOURCE).touch()
        self.args = dict(action='measure', mode='dialogue', source=SOURCE, start=3.5, end=5.25)
        self.local = Mock()
        routes = web.RouteTableDef()
        paths = SimpleNamespace(get_input_directory=lambda: str(self.inputs),
                                get_output_directory=lambda: str(self.outputs), models_dir=str(self.models))
        api.register(routes, self.local, paths)
        handlers = {r.path: r.handler for r in routes if r.method == 'POST'}
        self.post = handlers['/audio-retake/api/review']
        self.receive = handlers['/audio-retake/api/source']

    async def test_local_write_permission_precedes_body_parsing(self):
        self.local.side_effect = web.HTTPForbidden()
        for handler in (self.receive, self.post):
            req = request({})
            with self.assertRaises(web.HTTPForbidden):
                await handler(req)
            self.local.assert_called_with(req, write=True)
            req.json.assert_not_awaited()

    async def test_review_request_format_and_limit(self):
        compressed = request({})
        compressed.headers['Content-Encoding'] = 'gzip'
        for req in (compressed, request({}, 0), request({}, 8193), request({}, None), request({}, mime='text/plain')):
            self.assertEqual((await self.post(req)).status, 400)
            req.json.assert_not_awaited()
        self.assertEqual((await self.post(request(['scan']))).status, 400)

    async def test_system_errors_do_not_disclose_a_local_path(self):
        private = 'private_folder_name'
        with patch.object(api, 'check_video', side_effect=subprocess.TimeoutExpired(['ffprobe', private], 1)):
            probe = await self.receive(upload(b'abc'))
        with patch.object(api, 'analyse', side_effect=PermissionError(private)):
            analysis = await self.post(request(self.args))
        for response in (probe, analysis):
            self.assertEqual(response.status, 400)
            self.assertTrue(json.loads(response.body)['error'])
            self.assertNotIn(private, response.text)
        self.assertFalse(list(self.media.glob('*.part')))

    async def test_busy_and_failed_workers_release_their_own_locks(self):
        with api.REVIEW_LOCK:
            self.assertNotEqual((await self.post(request(self.args))).status, 200)
            self.assertTrue(api.REVIEW_LOCK.locked())
        async with api.UPLOAD_LOCK:
            self.assertEqual((await self.receive(upload(b'abc'))).status, 409)
        with patch.object(api, 'analyse', side_effect=ValueError('Bad selection')):
            self.assertEqual((await self.post(request(self.args))).status, 400)
        self.assertFalse(api.REVIEW_LOCK.locked())
        self.assertEqual((await self.post(request(self.args))).status, 200)

    async def test_cancelling_a_review_keeps_the_lock_until_the_worker_finishes(self):
        started = threading.Event()
        finish = threading.Event()

        def working(*args):
            started.set()
            finish.wait(5)
            return {}

        with patch.object(api, 'analyse', side_effect=working):
            task = asyncio.create_task(self.post(request(self.args)))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 3))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(api.REVIEW_LOCK.locked())
            finally:
                finish.set()
        self.assertTrue(await asyncio.to_thread(api.REVIEW_LOCK.acquire, True, 3))
        api.REVIEW_LOCK.release()

    def test_validate_sources_bounds_and_comparison_inputs_before_decoding(self):
        (self.media / GUIDE).touch()
        for name in TAKES:
            (self.renders / name).touch()
        args = dict(self.args, audio=GUIDE, point=[0., 1.], repairs=TAKES)
        invalid = [dict(mode='other'), dict(action='render'), dict(source='missing.mp4'),
                   dict(source='../' + SOURCE), dict(audio=SOURCE), dict(start=True),
                   dict(start=float('nan')), dict(end=float('inf')), dict(end=3.5),
                   dict(end=13.5), dict(lead=-.01), dict(lead=.1), dict(point=None),
                   dict(point=[False, .5]), dict(point=[1.01, .5]), dict(audio=None),
                   dict(repairs=TAKES * 2), dict(repairs=TAKES * 3), dict(repairs=[SOURCE])]
        with patch.object(speaker_review, 'review') as review:
            for changes in invalid:
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    api.analyse({**args, **changes}, *self.roots)
            review.assert_not_called()

    def test_scan_passes_the_stem_and_only_advertises_installed_models(self):
        (self.media / GUIDE).touch()
        args = dict(self.args, action='scan', audio=GUIDE, mode='singing')
        yn, model = api.names(self.models)
        with patch.object(scene_scan, 'scan', return_value={'duration': 6}) as scan:
            for file in (None, yn, model):
                if file:
                    file.parent.mkdir()
                    file.touch()
                result = api.analyse(args, *self.roots)
                scan.assert_called_with(self.media / SOURCE, 'singing', self.media / GUIDE)
                self.assertEqual(result, dict(duration=6, yunet=yn.is_file(), syncnet=model.is_file()))

    def test_animation_remains_manual_even_with_models(self):
        with patch.object(speaker_review, 'review') as review:
            result = api.analyse(dict(self.args, mode='animation'), *self.roots)
            review.assert_not_called()
        self.assertIsNone(result['source']['point'])
        self.assertIsNone(result['source']['score'])

    def test_compare_shares_one_trajectory_and_audio_but_isolates_failed_take(self):
        for path in api.names(self.models):
            path.parent.mkdir()
            path.touch()
        (self.media / GUIDE).touch()
        for name in TAKES:
            (self.renders / name).touch()
        args = dict(self.args, audio=GUIDE, point=[.1, .2], repairs=TAKES, lead=.02)
        with patch.object(sync_score, 'Scorer') as scorer, patch.object(
                speaker_review, 'review', side_effect=[{'score': 1}, ValueError('Bad take'), {'score': 2}]) as check:
            result = api.analyse(args, *self.roots)
        self.assertEqual([x['score'] for x in result['repairs']], [None, 2])
        self.assertEqual(result['source']['score'], 1)
        scorer.assert_called_once_with(api.names(self.models)[1])
        calls = check.call_args_list
        self.assertEqual(calls[0].args, (self.media / SOURCE, 3.5, 5.25))
        self.assertEqual([c.args for c in calls[1:]], [(self.renders / n, .02, 1.77) for n in TAKES])
        for call in calls:
            self.assertEqual(call.kwargs['point'], [.1, .2])
            self.assertEqual(call.kwargs['audio_path'], self.media / GUIDE)
            self.assertIs(call.kwargs['model_path'], scorer.return_value)
            self.assertIs(call.kwargs['trajectory'], calls[0].kwargs['trajectory'])

    async def test_invalid_uploads_never_publish_or_leave_partial_files(self):
        with patch.object(api, 'check_video') as probe:
            for req in (upload(b'x', ext='txt'), upload(), upload(b'x', size=api.MAX_SOURCE + 1),
                        upload(b'x', headers={'Content-Encoding': 'gzip'}),
                        upload(b'ab', size=3), upload(b'ab', b'cd', size=3)):
                self.assertEqual((await self.receive(req)).status, 400)
            probe.assert_not_called()
            probe.side_effect = ValueError('Invalid video')
            self.assertEqual((await self.receive(upload(b'abc'))).status, 400)
        self.assertEqual(list(self.media.iterdir()), [self.media / SOURCE])
        self.assertFalse(api.UPLOAD_LOCK.locked())

    async def test_cancelling_a_partial_upload_removes_the_staging_file(self):
        started = asyncio.Event()

        async def chunks(limit):
            yield b'abc'
            started.set()
            await asyncio.sleep(5)

        req = upload(size=6)
        req.content.iter_chunked = chunks
        task = asyncio.create_task(self.receive(req))
        await asyncio.wait_for(started.wait(), timeout=3)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(list(self.media.iterdir()), [self.media / SOURCE])
        self.assertFalse(api.UPLOAD_LOCK.locked())

    async def test_upload_exposes_only_the_name_after_validation(self):
        def probe(path):
            self.assertEqual(path.suffix, '.part')
            self.assertEqual(path.read_bytes(), b'abcdef')
        with patch.object(api, 'check_video', side_effect=probe) as check:
            response = await self.receive(upload(b'abc', b'def', ext='MOV'))
            check.assert_called_once()
        self.assertEqual(response.status, 200)
        name = json.loads(response.body)['name']
        self.assertRegex(name, r'^source_[a-f0-9]{32}\.mov$')
        self.assertEqual((self.media / name).read_bytes(), b'abcdef')
        self.assertFalse(list(self.media.glob('*.part')))

    @unittest.skipUnless(FFMPEG, 'FFmpeg and FFprobe required')
    async def test_audio_with_attached_cover_does_not_count_as_video(self):
        path = self.inputs / 'cover.mp4'
        await asyncio.to_thread(subprocess.run, [
            'ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'sine=458:d=0.25',
            '-f', 'lavfi', '-i', 'color=red:s=64x64:d=0.25', '-c:a', 'aac', '-c:v', 'mjpeg',
            '-disposition:v', 'attached_pic', '-frames:v', '1', str(path)], check=True)
        self.assertEqual((await self.receive(upload(path.read_bytes()))).status, 400)
        self.assertEqual(list(self.media.iterdir()), [self.media / SOURCE])

    @unittest.skipUnless(FFMPEG, 'FFmpeg and FFprobe required')
    async def test_upload_and_review_with_all_optional_models_absent(self):
        path = self.inputs / 'clip.mp4'
        await asyncio.to_thread(subprocess.run, [
            'ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'color=blue:s=64x64:r=25:d=1',
            '-f', 'lavfi', '-i', 'sine=frequency=440:d=1', '-c:v', 'mpeg4', '-c:a', 'aac', str(path)],
            check=True)
        with patch.dict(sys.modules, {'faster_whisper.utils': None, 'faster_whisper.vad': None}), \
                patch.object(socket.socket, 'connect') as connect, patch.object(socket, 'getaddrinfo') as dns:
            res = await self.receive(upload(path.read_bytes()))
            self.assertEqual(res.status, 200, res.text)
            args = dict(self.args, source=json.loads(res.body)['name'], start=0, end=1)
            res = await self.post(request(dict(args, action='scan')))
            self.assertEqual(res.status, 200, res.text)
            info = json.loads(res.body)
            self.assertEqual(info['method'], 'Audio energy')
            self.assertFalse(info['yunet'] or info['syncnet'])
            res = await self.post(request(args))
            self.assertEqual(res.status, 200, res.text)
            result = json.loads(res.body)['source']
            self.assertIsNone(result['point'])
            self.assertIsNone(result['score'])
            self.assertTrue(result['reason'])
            connect.assert_not_called()
            dns.assert_not_called()
