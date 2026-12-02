# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Offline contract/integration tests. Uses generated tones, never Fish credits."""
import asyncio
import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
import sys
sys.dont_write_bytecode = True
import fish_mcp as fish
import audition


class Owner:
    """Models one managing owner; clients never handle a credential value."""
    def __init__(self, expired=False, rejected=False):
        self.expired, self.rejected, self.reauth = expired, rejected, False
        self.persisted_generation = 0
        self.lock = asyncio.Lock()
        self.calls = []
        self.fail_tool = 0
        self.fail_inventory = 0

    async def request(self, method, params):
        self.calls.append((method, params))
        if method == 'config/mcpServer/reload':
            return {}
        if method == 'mcpServerStatus/list':
            if self.fail_inventory:
                self.fail_inventory -= 1
                raise fish.ManagedError('startup')
            async with self.lock:
                if self.expired:
                    if self.rejected:
                        self.reauth = True
                        raise fish.ManagedError('auth', True)
                    await asyncio.sleep(.001)
                    self.persisted_generation += 1
                    self.expired = False
            return {'data': [{'name': fish.SERVER, 'tools': {x: {'name': x} for x in
                ['get_voice', 'get_credit_balance', 'text_to_speech']}}]}
        if self.fail_tool:
            self.fail_tool -= 1
            raise fish.ManagedError('connection')
        return {'content': [], 'structuredContent': {'task_id': 'offline-task'}}


class AuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_bridge_does_not_spawn_or_mark_a_paid_attempt(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            arguments = root / 'request.json'
            arguments.write_text('{}')
            a = SimpleNamespace(command='call', output=root / 'result.json', thread='existing',
                arguments=arguments, socket=root / 'absent.sock', timeout=1, codex='codex', tool='text_to_speech')
            with patch.object(fish.asyncio, 'create_subprocess_exec') as spawn:
                with self.assertRaises(fish.ManagedError) as caught:
                    await fish.main(a)
                spawn.assert_not_called()
            self.assertEqual(caught.exception.code, 'bridge_unavailable')
            self.assertNotIn('ONE MCP login', str(caught.exception))
            self.assertFalse(a.output.exists())
            self.assertFalse(a.output.with_suffix('.json.attempt.json').exists())
            a.socket.write_text('ordinary file, not a socket')
            with self.assertRaises(fish.ManagedError):
                fish.control_socket(a.socket)

    async def test_doctor_distinguishes_legacy_credentials_and_bridge(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with contextlib.closing(sqlite3.connect(home / 'logs_2.sqlite')) as conn:
                conn.execute('CREATE TABLE logs(id INTEGER PRIMARY KEY, ts INTEGER, level TEXT, target TEXT, feedback_log_body TEXT)')
                # Out-of-order insertion reproduces buffered log ingestion. Only
                # the safe diagnostic category is allowed into a doctor report.
                conn.execute('INSERT INTO logs VALUES(1,200,?,?,?)', ('WARN', 'codex_mcp::rmcp_client',
                    'server_name="fish-audio" error=OAuth refresh credentials for server fish-audio are missing an authorization server issuer; SYNTHETIC_PRIVATE_BODY'))
                conn.execute('INSERT INTO logs VALUES(2,100,?,?,?)', ('WARN', 'codex_mcp::rmcp_client',
                    'server_name="fish-audio" error=older unrelated error'))
                conn.commit()
            with patch.dict(fish.os.environ, {'CODEX_HOME': tmp}), patch.object(fish, 'version', return_value='codex-cli 0.145.0'), patch.object(fish, 'desktop_owners', return_value=[{'version':'codex-cli 0.164.0-alpha.11.1', 'transport':'stdio'}]):
                report = fish.doctor()
            self.assertFalse(report['bridge']['available'])
            self.assertFalse(report['read_only_fish_verified'])
            self.assertTrue(report['client_version_mismatch'])
            self.assertEqual(report['last_recorded_auth_failure']['kind'], 'legacy_oauth_missing_issuer')
            self.assertTrue(report['last_recorded_auth_failure']['historical_only'])
            self.assertNotIn('SYNTHETIC_PRIVATE_BODY', json.dumps(report))

    async def test_expiry_renewed_in_owner(self):
        owner = Owner(expired=True)
        await fish.execute(owner, 'existing', 'call', 'get_voice', {})
        self.assertEqual(owner.persisted_generation, 1)

    async def test_shared_rotation_concurrency(self):
        owner = Owner(expired=True)
        await asyncio.gather(*(fish.execute(owner, 'existing', 'list') for _ in range(6)))
        self.assertEqual(owner.persisted_generation, 1)
        self.assertFalse(any('oauth' in m for m, _ in owner.calls))

    async def test_refresh_rejected_bounded_and_useful(self):
        owner = Owner(expired=True, rejected=True)
        with self.assertRaises(fish.ManagedError) as caught:
            await fish.execute(owner, 'existing', 'list')
        self.assertTrue(caught.exception.reauth)
        self.assertIn('ONE MCP login', str(caught.exception))
        self.assertEqual(sum(m == 'config/mcpServer/reload' for m, _ in owner.calls), 1)

    async def test_read_only_reconnect_and_mutation_never_replayed(self):
        owner = Owner(); owner.fail_tool = 1
        await fish.execute(owner, 'existing', 'call', 'get_voice', {})
        self.assertEqual(sum(m == 'mcpServer/tool/call' for m, _ in owner.calls), 2)
        owner = Owner(); owner.fail_tool = 1
        with self.assertRaises(fish.ManagedError) as caught:
            await fish.execute(owner, 'existing', 'call', 'text_to_speech', {})
        self.assertEqual(caught.exception.code, 'ambiguous_mutation')
        self.assertEqual(sum(m == 'mcpServer/tool/call' for m, _ in owner.calls), 1)

    async def test_new_owner_inventory_after_stale_connection(self):
        owner = Owner(); owner.fail_inventory = 1
        await fish.execute(owner, 'existing', 'list')
        self.assertEqual(sum(m == 'config/mcpServer/reload' for m, _ in owner.calls), 1)

    async def test_result_publication_preserves_existing_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'result.json'
            fish.save_new(path, {'structuredContent': {'task_id': 'offline-saved'}})
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                fish.save_new(path, {'structuredContent': {'task_id': 'different-task'}})
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    async def test_rpc_framing_timeout_and_sanitized_error(self):
        rpc = fish.OwnerRPC(timeout=.1)
        class Input:
            def __init__(self): self.messages=[]
            def write(self, b): self.messages.append(json.loads(b))
            async def drain(self): pass
        class Process: pass
        rpc.proc = Process(); rpc.proc.stdin = Input(); rpc.proc.stdout = asyncio.StreamReader()
        rpc.proc.stdout.feed_data(b'{"method":"mcpServer/startupStatus/updated","params":{"name":"fish-audio","failureReason":"reauthenticationRequired"}}\n')
        rpc.proc.stdout.feed_data(b'{"id":1,"error":{"code":-1,"message":"SYNTHETIC_PRIVATE_ERROR"}}\n')
        with self.assertRaises(fish.ManagedError) as caught:
            await rpc.request('mcpServerStatus/list', {})
        self.assertNotIn('SYNTHETIC_PRIVATE_ERROR', str(caught.exception))
        self.assertTrue(caught.exception.reauth)
        with self.assertRaises(fish.ManagedError):
            await rpc.request('mcpServerStatus/list', {})


class AuditionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ledger = self.root / 'takes.json'
        self.site = self.root / 'site'
        for name, frequency in [('a', 440), ('b', 660)]:
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                f'sine=frequency={frequency}:duration=0.2', str(self.root / (name + '.wav'))], check=True)
        self.data = {'project_id': 'offline-fixture', 'current_edit': 'V004', 'lines': [
            {'id': 'line-1', 'text': 'Canonical wording', 'references': {'isolated': {'path': 'a.wav', 'provenance': 'synthetic tone'}}, 'takes': [
                {'id': 'line-1-A', 'label': 'A', 'kind': 'candidate', 'raw': 'a.wav', 'master': 'a.wav', 'tts_text': 'TTS spelling', 'task_id': 'offline-a'}]},
            {'id': 'line-2', 'text': 'Second line', 'takes': [
                {'id': 'line-2-A', 'label': 'A', 'raw': 'b.wav', 'master': 'b.wav'}]}], 'choices': {}}
        audition.atomic(self.ledger, self.data)

    def test_embedded_preview_audio_decodes_without_sibling_files(self):
        audition.build(self.ledger, self.site)
        html = (self.site / 'index.html').read_text()
        payload = html.split('const data=', 1)[1].split(';\nconst key=', 1)[0]
        data = json.loads(payload)
        self.assertIn("data.audio_assets?.[src]||src", html)
        self.assertEqual(len(data['audio_assets']), 2)  # Shared reference/take is deduplicated.
        for line in data['lines']:
            for item in line['references'] + line['takes']:
                encoded = data['audio_assets'][item['src']]
                self.assertTrue(encoded.startswith('data:audio/mpeg;base64,'))
                audio = base64.b64decode(encoded.split(',', 1)[1], validate=True)
                subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-f', 'null', '-'],
                    input=audio, check=True, capture_output=True)

    def test_add_takes_choices_promote_and_cache(self):
        first = audition.build(self.ledger, self.site)
        original = self.root / 'a.wav'
        before = audition.digest(original)
        preview = self.site / first['lines'][0]['takes'][0]['src']
        stamp = preview.stat().st_mtime_ns
        audition.choose(self.ledger, {'line-1': 'line-1-A'})
        audition.record(self.ledger, 'line-1', {'id': 'line-1-E', 'label': 'E', 'raw': 'b.wav', 'kind': 'candidate'})
        rebuilt = audition.build(self.ledger, self.site)
        self.assertEqual(rebuilt['choices']['line-1'], 'line-1-A')
        self.assertEqual(preview.stat().st_mtime_ns, stamp)
        self.assertEqual(audition.digest(original), before)
        self.assertEqual(len(rebuilt['lines'][0]['takes']), 2)
        with self.assertRaises(ValueError):
            audition.record(self.ledger, 'line-1', {'id': 'line-1-A', 'label': 'A', 'raw': 'b.wav'})
        with self.assertRaises(ValueError):
            audition.choose(self.ledger, {'line-1': 'line-2-A'})
        manifest = self.root / 'story.json'
        story = {'cues': [{'id': 'line-1', 'voice': {'path': 'old.wav', 'in': 5, 'out': 7, 'offset': .1}},
                          {'id': 'line-2', 'voice': {'path': 'untouched.wav'}}]}
        audition.atomic(manifest, story)
        self.assertEqual(audition.promote(self.ledger, manifest), ['line-1'])
        actual = audition.read(manifest)
        self.assertEqual(actual['cues'][1], story['cues'][1])
        self.assertNotIn('out', actual['cues'][0]['voice'])
        self.assertEqual(actual['cues'][0]['voice']['in'], 0)
        self.assertIn('V004', (self.root / 'audition-status.md').read_text())
        self.assertEqual(audition.promote(self.ledger, manifest), [])
        # Embedded manifest and local relative media make the player usable offline.
        html = (self.site / 'index.html').read_text()
        self.assertNotIn('/*DATA*/{}', html)
        for line in rebuilt['lines']:
            for item in line['takes'] + line['references']:
                self.assertTrue((self.site / item['src']).is_file())
                self.assertTrue((self.site / item['raw']).is_file())

    def test_recover_saved_tasks_reuses_download_and_survives_failure(self):
        import http.server
        import threading
        class Handler(http.server.BaseHTTPRequestHandler):
            requests = 0
            def do_GET(inner):
                Handler.requests += 1
                inner.send_response(200); inner.end_headers()
                inner.wfile.write((self.root / 'a.wav').read_bytes())
            def log_message(self, *args): pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            result = self.root / 'result.json'
            audition.atomic(result, {'structuredContent': {'task_id': 'offline-recovered',
                'audio_url': f'http://127.0.0.1:{server.server_port}/tone.wav'}})
            audition.record(self.ledger, 'line-1', {'id': 'line-1-R', 'label': 'R', 'kind': 'repair'})
            audition.recover(self.ledger, 'line-1-R', result, True)
            data = audition.read(self.ledger)
            take = next(t for t in data['lines'][0]['takes'] if t['id'] == 'line-1-R')
            self.assertEqual(take['task_id'], 'offline-recovered')
            self.assertEqual((self.root / take['raw']).read_bytes(), (self.root / 'a.wav').read_bytes())
            self.assertTrue(audition.recover(self.ledger, 'line-1-R', result, True)['reused_download'])
            self.assertEqual(Handler.requests, 1)
            audition.record(self.ledger, 'line-1', {'id': 'line-1-F', 'label': 'F', 'kind': 'repair'})
            audition.atomic(result, {'structuredContent': {'task_id': 'offline-failed-download', 'audio_url': 'invalid'}})
            with self.assertRaises(ValueError):
                audition.recover(self.ledger, 'line-1-F', result, True)
            failed = next(t for t in audition.read(self.ledger)['lines'][0]['takes'] if t['id'] == 'line-1-F')
            self.assertEqual(failed['task_id'], 'offline-failed-download')
            self.assertEqual(failed['state'], 'result_saved')
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_detached_server_lifecycle_choices_and_restart(self):
        class Args: pass
        a=Args(); a.ledger=self.ledger; a.out=self.site; a.port=0; a.command='start'
        state = audition.lifecycle(a)
        self.addCleanup(lambda: subprocess.run(['kill', str(state['pid'])], capture_output=True))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for suffix in ['/index.html', '/manifest.json']:
            with opener.open(state['url'] + suffix) as r:
                self.assertEqual(r.status, 200)
        manifest = audition.read(self.site / 'manifest.json')
        with opener.open(state['url'] + '/' + manifest['lines'][0]['takes'][0]['src']) as r:
            self.assertTrue(r.read().startswith(b'RIFF'))
        request = urllib.request.Request(state['url'] + '/api/choices',
            data=b'{"choices":{"line-1":"line-1-A"}}',
            headers={'Content-Type':'application/json', 'Origin':state['url']})
        with opener.open(request) as r:
            self.assertEqual(json.load(r)['choices']['line-1'], 'line-1-A')
        self.assertEqual(audition.read(self.ledger)['choices']['line-1'], 'line-1-A')
        self.assertEqual(audition.lifecycle(a)['pid'], state['pid'])
        a.command='stop'; self.assertTrue(audition.lifecycle(a)['stopped'])
        a.command='status'; self.assertFalse(audition.lifecycle(a)['running'])
        a.command='start'; restarted = audition.lifecycle(a)
        self.addCleanup(lambda: subprocess.run(['kill', str(restarted['pid'])], capture_output=True))
        self.assertNotEqual(restarted['server_id'], state['server_id'])
        self.assertEqual(audition.read(self.ledger)['choices']['line-1'], 'line-1-A')
        a.command='stop'; audition.lifecycle(a)


if __name__ == '__main__':
    unittest.main()
