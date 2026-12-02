# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Resume-aware take ledger, portable auditions, and a detached loopback server."""
import argparse
import base64
import contextlib
import fcntl
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.parse
import uuid


def read(path):
    return json.loads(Path(path).read_text())


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextlib.contextmanager
def locked(path):
    with Path(str(path) + '.lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def validate(data):
    if not isinstance(data.get('project_id'), str) or not data['project_id']:
        raise ValueError('project_id is required and must remain stable across rebuilds')
    lines, takes = {}, {}
    for line in data['lines']:
        if line['id'] in lines or not isinstance(line.get('text'), str):
            raise ValueError('Unique line IDs and canonical text required')
        lines[line['id']] = line
        labels = set()
        for take in line.get('takes', []):
            if take['id'] in takes or take['label'] in labels:
                raise ValueError('Take IDs are globally unique; labels are unique within a line')
            if take.get('kind', 'candidate') not in {'candidate', 'repair'}:
                raise ValueError('kind must distinguish candidate from repair')
            takes[take['id']] = (line['id'], take)
            labels.add(take['label'])
    for line_id, take_id in data.get('choices', {}).items():
        if take_id not in takes or takes[take_id][0] != line_id:
            raise ValueError('Choice must refer to an existing take of the same line')
    return lines, takes


def choose(ledger, choices):
    with locked(ledger):
        data = read(ledger)
        _, takes = validate(data)
        for line, take in choices.items():
            if take not in takes or takes[take][0] != line:
                raise ValueError('Unknown line/take in choices; existing choices preserved')
        changed = {k: v for k, v in choices.items() if data.get('choices', {}).get(k) != v}
        if changed:
            data.setdefault('choice_history', []).append({'at': time.time(),
                'previous': {k: data.get('choices', {}).get(k) for k in changed}, 'choices': changed})
            data.setdefault('choices', {}).update(changed)
            data['revision'] = data.get('revision', 0) + 1
            atomic(ledger, data)
        return data.get('choices', {})


def record(ledger, line_id, take):
    """Append/update provider recovery fields without replacing approved media/identity."""
    with locked(ledger):
        data = read(ledger)
        lines, takes = validate(data)
        if line_id not in lines:
            raise ValueError('Unknown line')
        if take['id'] in takes:
            old_line, old = takes[take['id']]
            if old_line != line_id or any(old.get(k) is not None and old.get(k) != take.get(k, old.get(k))
                    for k in ['label', 'raw', 'tts_text', 'voice_id', 'model', 'language', 'task_id', 'result_file']):
                raise ValueError('Take identity/media are immutable; add a new take ID')
            old.update(take)
        else:
            lines[line_id].setdefault('takes', []).append(take)
        validate(data)
        atomic(ledger, data)


def recover(ledger, take_id, result_file=None, download=False):
    """Attach an existing provider result and optionally download it; never generate."""
    with locked(ledger):
        data = read(ledger)
        _, takes = validate(data)
        if take_id not in takes:
            raise ValueError('Record a stable take ID before recovery')
        take = takes[take_id][1]
        result_file = result_file or (ledger.parent / take['result_file'])
        result = read(result_file)
        payload = result.get('structuredContent') or {}
        if not payload:
            for content in result.get('content', []):
                if content.get('type') == 'text':
                    try:
                        payload = json.loads(content['text'])
                        if isinstance(payload, dict) and payload.get('task_id'):
                            break
                    except ValueError:
                        continue
        if not isinstance(payload, dict) or not payload.get('task_id'):
            raise ValueError('No provider task ID; recover through the live provider task schema first')
        if take.get('task_id') and take['task_id'] != payload['task_id']:
            raise ValueError('Result belongs to a different task; existing take preserved')
        take['task_id'] = payload['task_id']
        take['result_file'] = os.path.relpath(result_file, ledger.parent)
        take['state'] = 'result_saved'
        atomic(ledger, data)  # Recovery survives a later download failure.
        if download:
            if take.get('raw') and (ledger.parent / take['raw']).is_file():
                return {'task_id': take['task_id'], 'reused_download': True}
            url = payload.get('audio_url', '')
            parsed = urllib.parse.urlsplit(url)
            if parsed.scheme not in {'https', 'http'} or parsed.username or parsed.password:
                raise ValueError('Result needs a valid audio URL; recover task output without regenerating')
            raw = ledger.parent / (take.get('raw') or ('raw/' + hashlib.sha256(take_id.encode()).hexdigest()[:24] + '.audio'))
            raw.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=raw.parent, prefix='.download-')
            try:
                with os.fdopen(fd, 'wb') as f, urllib.request.urlopen(url, timeout=60) as response:
                    shutil.copyfileobj(response, f)
                subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', temp, '-map', '0:a:0', '-f', 'null', '-'],
                               check=True, capture_output=True)
                os.replace(temp, raw)
            except (OSError, subprocess.SubprocessError):
                raise ValueError('Download/decode failed; provider task/result saved. Retry recovery, not TTS.') from None
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
            take['raw'] = os.path.relpath(raw, ledger.parent)
            take['state'] = 'downloaded'
            atomic(ledger, data)
        return {'task_id': take['task_id'], 'state': take['state']}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def asset(root, site, spec):
    if isinstance(spec, str):
        spec = {'path': spec}
    source = (root / spec['path']).resolve()
    sha = digest(source)
    raw = site / 'raw' / (sha + source.suffix.lower())
    if not raw.exists():
        shutil.copyfile(source, raw)
    recipe = {k: spec[k] for k in ['in', 'out', 'gain_db'] if k in spec}
    key = hashlib.sha256((sha + json.dumps(recipe, sort_keys=True) + 'preview-loudnorm-v1').encode()).hexdigest()
    preview = site / 'preview' / (key + '.wav')
    if not preview.exists():
        filters = []
        start = spec.get('in', 0)
        end = spec.get('out')
        if not isinstance(start, (int, float)) or start < 0 or (end is not None and end <= start):
            raise ValueError('Invalid preview trim')
        filters += [f'atrim=start={start}' + (f':end={end}' if end is not None else ''), 'asetpts=PTS-STARTPTS']
        if spec.get('gain_db'):
            filters += [f"volume={float(spec['gain_db'])}dB"]
        filters += ['loudnorm=I=-16:TP=-2:LRA=8']
        temp = preview.with_suffix('.part.wav')
        try:
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(source), '-af', ','.join(filters),
                '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', str(temp)], check=True, capture_output=True)
            os.replace(temp, preview)
        finally:
            temp.unlink(missing_ok=True)
    return {'src': str(preview.relative_to(site)), 'raw': str(raw.relative_to(site)),
            'source_sha256': sha, 'preview_processing': 'Natural speed; requested trim, -16 LUFS/-2 dBTP preview only'}


def build(ledger, out):
    out.mkdir(parents=True, exist_ok=True)
    with locked(out / '.build'):
        return build_locked(ledger, out)


def build_locked(ledger, out):
    data = read(ledger)
    validate(data)
    out.mkdir(parents=True, exist_ok=True)
    for folder in ['raw', 'preview']:
        (out / folder).mkdir(exist_ok=True)
    view = {'project_id': data['project_id'], 'title': data.get('title', data['project_id']),
            'choices': data.get('choices', {}), 'revision': data.get('revision', 0),
            'pronunciation_tests': data.get('pronunciation_tests', []), 'lines': []}
    for line in data['lines']:
        row = {'id': line['id'], 'text': line['text'], 'character': line.get('character', ''),
               'issues': line.get('issues', []), 'references': [], 'takes': []}
        for name, spec in line.get('references', {}).items():
            row['references'].append({'label': name, **asset(ledger.parent, out, spec),
                                      'provenance': spec.get('provenance', '') if isinstance(spec, dict) else ''})
        for take in line.get('takes', []):
            if not take.get('raw'):
                continue  # Submitted tasks remain in ledger but are not playable yet.
            spec = {'path': take['raw'], **take.get('preview', {})}
            spec['path'] = take['raw']  # Preview settings cannot substitute a different raw source.
            row['takes'].append({k: take.get(k) for k in ['id', 'label', 'kind', 'style', 'review', 'issues']}
                                | asset(ledger.parent, out, spec))
        view['lines'].append(row)
    atomic(out / 'manifest.json', view)
    # Embedded audio also works when a file viewer has no filesystem base URL.
    # Keep lossless previews and raw downloads beside the page for editing.
    audio_assets = {}
    for line in view['lines']:
        for item in line['references'] + line['takes']:
            src = item['src']
            if src in audio_assets:
                continue
            wav = out / src
            mp3 = wav.with_suffix('.mp3')
            if not mp3.exists():
                temp = mp3.with_suffix('.part.mp3')
                try:
                    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(wav),
                        '-c:a', 'libmp3lame', '-b:a', '128k', str(temp)],
                        check=True, capture_output=True)
                    os.replace(temp, mp3)
                finally:
                    temp.unlink(missing_ok=True)
            audio_assets[src] = 'data:audio/mpeg;base64,' + base64.b64encode(mp3.read_bytes()).decode('ascii')
    view['audio_assets'] = audio_assets
    # Embedded data permits file:// use without fetch/CORS. Escape script boundaries.
    payload = json.dumps(view, ensure_ascii=False).replace('<', '\\u003c')
    template = Path(__file__).with_name('audition.html').read_text()
    (out / 'index.html').write_text(template.replace('/*DATA*/{}', payload))
    (out / 'README.txt').write_text(
        'Open index.html directly for offline playback. Keep raw/ and preview/ beside it.\n'
        'Choices persist in this browser; Export choices makes a portable backup. Import with audition.py choose.\n'
        'More takes exports a line request; it does not generate or spend credits. Rebuild the same folder after appending takes.\n'
        'For durable loopback serving: uv run /absolute/path/audition.py start LEDGER --out THIS_FOLDER\n'
        'Use status and stop with the same arguments. A running server writes choices to the authoritative ledger.\n')
    return view


def promote(ledger, manifest):
    """Update only selected cue voice references; content-addressed story build handles reuse."""
    with locked(ledger):
        data = read(ledger)
        _, takes = validate(data)
        story = read(manifest)
        changed = []
        for line, take_id in data.get('choices', {}).items():
            take = takes[take_id][1]
            if not take.get('master'):
                raise ValueError('Promotion requires a separately reviewed master; preview audio is not a master')
            master = (ledger.parent / take['master']).resolve()
            if not master.is_file():
                raise ValueError('Selected master missing')
            cues = [c for c in story['cues'] if c['id'] == line]
            if len(cues) != 1:
                raise ValueError('Stable line ID must map to exactly one cue')
            voice = dict(cues[0].get('voice') or {})
            voice['path'] = os.path.relpath(master, manifest.parent)
            # Per-line master files already contain the reviewed trim. Never retain a
            # previous block's in/out into a newly promoted standalone master.
            voice.update({'in': 0})
            voice.pop('out', None)
            if voice != cues[0].get('voice'):
                cues[0]['voice'] = voice
                changed.append(line)
        # Validate all selections before committing any manifest changes.
        atomic(manifest, story)
        data['promotion'] = {'manifest': str(manifest.resolve()), 'sha256': digest(manifest),
                             'choices': data.get('choices', {}), 'changed_lines': changed, 'at': time.time()}
        atomic(ledger, data)
        # Guide is derived from authoritative ledger status, never hand-maintained version text.
        guide = ledger.parent / data.get('status_guide', 'audition-status.md')
        guide.write_text(f"Current edit: {data.get('current_edit', 'unspecified')}\n\n"
                         f"Manifest: {manifest}\n\nSelected: {len(data.get('choices', {}))} lines.\n"
                         'Perceptual review: ' + data.get('perceptual_review', 'pending') + '\n')
        return changed


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/health':
            return self.reply({'server_id': self.server.server_id, 'pid': os.getpid()})
        if self.path == '/api/choices':
            return self.reply({'choices': read(self.server.ledger).get('choices', {})})
        return super().do_GET()

    def do_POST(self):
        # No cross-origin writes, including form posts from arbitrary websites.
        origin = self.headers.get('Origin')
        expected = f'http://127.0.0.1:{self.server.server_port}'
        if self.path != '/api/choices' or origin != expected or self.headers.get('Content-Type') != 'application/json':
            return self.send_error(403)
        try:
            n = int(self.headers.get('Content-Length', '0'))
            if not 0 < n <= 65536:
                raise ValueError('Invalid payload')
            request = json.loads(self.rfile.read(n))
            choices = choose(self.server.ledger, request['choices'])
            self.reply({'choices': choices})
        except (ValueError, KeyError, TypeError):
            self.send_error(400)

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)


def health(state):
    try:
        # Local lifecycle probes must bypass configured internet proxies.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(state['url'] + '/health', timeout=2) as r:
            value = json.load(r)
        return value.get('server_id') == state['server_id'] and value.get('pid') == state['pid']
    except (OSError, ValueError, KeyError):
        return False


def lifecycle(a):
    a.out.mkdir(parents=True, exist_ok=True)
    with locked(a.out / '.lifecycle'):
        return lifecycle_locked(a)


def lifecycle_locked(a):
    statefile = a.out / '.server.json'
    state = read(statefile) if statefile.exists() else {}
    alive = bool(state) and health(state)
    if a.command == 'status':
        return {'running': alive, 'url': state.get('url'), 'offline': str(a.out / 'index.html')}
    if a.command == 'stop':
        if alive:
            os.kill(state['pid'], signal.SIGTERM)
        statefile.unlink(missing_ok=True)
        return {'stopped': alive}
    if alive:
        return state
    build(a.ledger, a.out)
    server_id = uuid.uuid4().hex
    # Double-fork so closing this CLI/chat does not terminate the player and no
    # unreaped Popen object is left in the caller. Linux/Unix user environment.
    launcher = os.fork()
    if launcher == 0:
        try:
            os.setsid()
            if os.fork() != 0:
                os._exit(0)
            with open(os.devnull, 'rb') as null, (a.out / '.server.log').open('ab') as log:
                os.dup2(null.fileno(), 0)
                os.dup2(log.fileno(), 1)
                os.dup2(log.fileno(), 2)
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), 'serve', str(a.ledger),
                    '--out', str(a.out), '--port', str(a.port), '--server-id', server_id])
        finally:
            os._exit(127)
    os.waitpid(launcher, 0)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if statefile.exists():
            state = read(statefile)
            if state.get('server_id') == server_id and health(state):
                return state
        time.sleep(.1)
    raise ValueError('Server failed to start; offline index.html is usable; inspect .server.log')


def serve(a):
    def handler(*args, **kwargs):
        return Handler(*args, directory=str(a.out), **kwargs)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', a.port), handler)
    server.server_id, server.ledger = a.server_id, a.ledger
    atomic(a.out / '.server.json', {'pid': os.getpid(), 'server_id': a.server_id,
        'url': f'http://127.0.0.1:{server.server_port}', 'ledger': str(a.ledger)})
    server.serve_forever()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['validate', 'build', 'record', 'recover', 'choose', 'promote', 'start', 'status', 'stop', 'serve'])
    p.add_argument('ledger', type=Path)
    p.add_argument('--out', type=Path)
    p.add_argument('--input', type=Path, help='Take JSON for record; {choices:{line:take}} for choose')
    p.add_argument('--line')
    p.add_argument('--take')
    p.add_argument('--download', action='store_true')
    p.add_argument('--manifest', type=Path)
    p.add_argument('--port', type=int, default=0)
    p.add_argument('--server-id', default='foreground')
    a = p.parse_args()
    a.ledger = a.ledger.resolve()
    if a.out:
        a.out = a.out.resolve()
    if a.command in {'build', 'start', 'status', 'stop', 'serve'} and not a.out:
        p.error('--out required')
    if a.command == 'validate':
        validate(read(a.ledger)); result = {'valid': True}
    elif a.command == 'build':
        build(a.ledger, a.out); result = {'offline': str(a.out / 'index.html')}
    elif a.command == 'record':
        if not a.input or not a.line:
            p.error('record needs --line and --input')
        record(a.ledger, a.line, read(a.input)); result = {'recorded': a.line}
    elif a.command == 'recover':
        if not a.take:
            p.error('recover needs --take')
        result = recover(a.ledger, a.take, a.input.resolve() if a.input else None, a.download)
    elif a.command == 'choose':
        if not a.input:
            p.error('choose needs --input exported choices JSON')
        imported = read(a.input)
        if imported.get('project_id') != read(a.ledger)['project_id']:
            raise ValueError('Choices are from another project')
        result = choose(a.ledger, imported['choices'])
    elif a.command == 'promote':
        if not a.manifest:
            p.error('promote needs --manifest')
        result = {'changed_lines': promote(a.ledger, a.manifest.resolve())}
    elif a.command == 'serve':
        return serve(a)
    else:
        result = lifecycle(a)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
        raise SystemExit(f'Audition: {e}') from None
