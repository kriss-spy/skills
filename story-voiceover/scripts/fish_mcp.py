# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Call Fish through the running Codex app-server owner; never read OAuth secrets."""
import argparse
import asyncio
from contextlib import closing
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SERVER = 'fish-audio'
READ_ONLY = {'get_voice', 'get_credit_balance'}
RECOVERY = ('Use a supported connection refresh in the owning Codex client, then verify get_voice or '
            'get_credit_balance through that same connection. Reconnect/Authenticate starts interactive OAuth; '
            'only after explicit renewal failure or missing issuer metadata, use ONE MCP login flow and verify again. '
            'Do not restart/update the desktop app or replay a generation to test auth.')

DESKTOP_RECOVERY = ('Use the owning desktop connection. If its runtime explicitly reports '
    'missing authorization-server issuer metadata or reauthenticationRequired, complete ONE '
    'Fish Reconnect prompt (or Settings > MCP servers > Local > fish-audio > Authenticate). '
    'That is interactive OAuth, not silent refresh. After its callback, verify a native '
    'get_credit_balance/get_voice call; otherwise authentication remains unverified.')


def control_socket(socket=None):
    """Only the known daemon endpoint or an explicitly verified endpoint is eligible."""
    path = Path(socket) if socket else Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'app-server-control/app-server-control.sock'
    try:
        if stat.S_ISSOCK(path.stat().st_mode):
            return path
    except OSError:
        pass
    raise ManagedError('bridge_unavailable')


def version(executable):
    try:
        result = subprocess.run([str(executable), '--version'], capture_output=True, text=True, timeout=5)
        value = result.stdout.strip()
        # Version output only; never return arbitrary child diagnostics.
        if result.returncode == 0 and value.startswith('codex-cli ') and len(value) < 100:
            return value
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def desktop_owners():
    """Read process metadata; never attach to pipes or guess other socket protocols."""
    owners = {}
    for item in Path('/proc').glob('[0-9]*'):
        try:
            exe = (item / 'exe').resolve(strict=True)
            if exe.name != 'codex':
                continue
            args = (item / 'cmdline').read_bytes().split(b'\0')
            if b'app-server' not in args:
                continue
            transport = 'stdio'
            for i, arg in enumerate(args):
                value = args[i+1] if arg == b'--listen' and i+1 < len(args) else arg.removeprefix(b'--listen=') if arg.startswith(b'--listen=') else b''
                if value and value != b'stdio://':
                    transport = 'explicit_listener'
            owners[str(exe)] = {'executable': str(exe), 'version': version(exe), 'transport': transport}
        except (OSError, RuntimeError):
            continue
    return list(owners.values())


def historical_auth_failure(home):
    """Classify one known local diagnostic; omit log bodies, URLs and credential data."""
    path = home / 'logs_2.sqlite'
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
            row = conn.execute("SELECT ts, feedback_log_body FROM logs WHERE target = 'codex_mcp::rmcp_client' "
                "AND level IN ('WARN', 'ERROR') AND feedback_log_body LIKE '%server_name=\"fish-audio\"%' "
                "ORDER BY ts DESC, id DESC LIMIT 1").fetchone()
        if not row:
            return None
        body = row[1] or ''
        if 'OAuth refresh credentials for server fish-audio are missing an authorization server issuer' in body:
            kind = 'legacy_oauth_missing_issuer'
        elif 'failed to resolve OAuth metadata' in body:
            kind = 'oauth_metadata_discovery_failed'
        else:
            kind = 'other_startup_failure'
        return {'kind': kind, 'recorded_at_utc': datetime.fromtimestamp(row[0], timezone.utc).isoformat(),
                'historical_only': True}
    except (OSError, sqlite3.Error, ValueError, OverflowError):
        return None


def doctor(socket=None, codex='codex'):
    home = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')).resolve()
    try:
        endpoint = str(control_socket(socket))
    except ManagedError:
        endpoint = None
    executable = shutil.which(codex)
    owners = desktop_owners()
    cli_version = version(executable) if executable else None
    return {'read_only_fish_verified': False, 'bridge': {'available': endpoint is not None,
            'control_socket': endpoint, 'state': 'proxy_available_not_yet_verified' if endpoint else 'native_desktop_connection_required'},
        'cli': {'executable': executable, 'version': cli_version}, 'running_owners': owners,
        'client_version_mismatch': any(o['version'] and cli_version and o['version'] != cli_version for o in owners),
        'last_recorded_auth_failure': historical_auth_failure(home),
        'next_action': DESKTOP_RECOVERY,
        'notes': ['A missing control socket is a local bridge limitation, not an OAuth failure.',
                  'Desktop stdio and daemon proxy are different transports; do not start another credential owner.',
                  'Historical diagnostics and offline tests do not certify current Fish authentication.']}


class ManagedError(Exception):
    def __init__(self, code='transport', reauth=False):
        self.code, self.reauth = code, reauth
        # Never include server error messages: they may contain credentials/URLs.
        reason = {
            'bridge_unavailable': 'No supported Codex daemon control socket is available. The desktop uses its own connection; proxy cannot attach to its stdio. Run doctor and use native desktop tools. ',
            'owner_unavailable': 'Running owner unavailable: verify its host/control socket and pass --socket if needed. This does not establish OAuth failure. ',
            'unknown_tool': 'Tool name is absent from the live Fish schema; inspect list output. ',
            'tool_error': 'Fish returned a tool error; inspect the saved result before recovery. ',
            -32601: 'Installed owner does not support this app-server method; use a compatible managed client. ',
        }.get(code, 'Managed Fish connection needs recovery. ')
        super().__init__(reason if code == 'bridge_unavailable' else reason + RECOVERY)


class LocalError(Exception):
    pass


class OwnerRPC:
    """A proxy attaches to the existing owner, never starts a second credential manager."""
    def __init__(self, socket=None, timeout=90, codex='codex'):
        self.socket, self.timeout, self.serial = socket, timeout, 0
        self.codex = codex
        self.reauth = False

    async def __aenter__(self):
        endpoint = control_socket(self.socket)
        command = [self.codex, 'app-server', 'proxy', '--sock', str(endpoint)]
        self.proc = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=8 * 1024 * 1024)
        try:
            await self.request('initialize', {'clientInfo': {'name': 'story_fish', 'version': '2'},
                                             'capabilities': {'experimentalApi': True}})
            await self.send({'method': 'initialized'})
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def __aexit__(self, *args):
        if self.proc.returncode is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 3)
            except asyncio.TimeoutError:
                self.proc.kill()
                await self.proc.wait()

    async def send(self, message):
        self.proc.stdin.write((json.dumps(message) + '\n').encode())
        await self.proc.stdin.drain()

    async def request(self, method, params):
        self.serial += 1
        request_id = self.serial
        await self.send({'id': request_id, 'method': method, 'params': params})
        try:
            async with asyncio.timeout(self.timeout):
                while True:
                    line = await self.proc.stdout.readline()
                    if not line:
                        raise ManagedError('owner_unavailable')
                    msg = json.loads(line)
                    if msg.get('method') == 'mcpServer/startupStatus/updated':
                        p = msg.get('params', {})
                        if p.get('name') == SERVER:
                            self.reauth = p.get('failureReason') == 'reauthenticationRequired'
                    if 'method' in msg and 'id' in msg:
                        # Never silently accept downstream login/approval requests.
                        await self.send({'id': msg['id'], 'error': {'code': -32000,
                                             'message': 'Use the owning Codex UI for interaction'}})
                    if msg.get('id') == request_id and 'method' not in msg:
                        if 'error' in msg:
                            code = msg['error'].get('code')
                            raise ManagedError(code if isinstance(code, int) else 'rpc', self.reauth)
                        return msg['result']
        except (asyncio.TimeoutError, ValueError, OSError):
            raise ManagedError('transport', self.reauth) from None


async def inventory(rpc, thread):
    cursor, found = None, []
    while True:
        params = {'threadId': thread, 'detail': 'toolsAndAuthOnly'}
        if cursor:
            params['cursor'] = cursor
        result = await rpc.request('mcpServerStatus/list', params)
        found.extend(s for s in result['data'] if s['name'] == SERVER)
        cursor = result.get('nextCursor')
        if not cursor:
            break
    if len(found) != 1 or not found[0].get('tools'):
        raise ManagedError('fish_unavailable', rpc.reauth)
    return found[0]


async def execute(rpc, thread, command, tool=None, arguments=None):
    # Discovery is safe to repeat once; reload queues refresh in the owner, not a
    # second script doing OAuth. Queued reload may require the client's next turn.
    try:
        status = await inventory(rpc, thread)
    except ManagedError:
        await rpc.request('config/mcpServer/reload', {})
        status = await inventory(rpc, thread)
    if command == 'list':
        return status
    tools = list(status['tools'].values())
    if not any(t['name'] == tool for t in tools):
        raise ManagedError('unknown_tool')
    try:
        return await rpc.request('mcpServer/tool/call',
            {'threadId': thread, 'server': SERVER, 'tool': tool, 'arguments': arguments})
    except ManagedError:
        if tool not in READ_ONLY:
            raise ManagedError('ambiguous_mutation') from None
        # Bounded recovery is only for the explicit read-only allowlist.
        await rpc.request('config/mcpServer/reload', {})
        await inventory(rpc, thread)
        return await rpc.request('mcpServer/tool/call',
            {'threadId': thread, 'server': SERVER, 'tool': tool, 'arguments': arguments})


def save_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        # Publish a complete file without overwriting a concurrently saved result.
        os.link(temp, path)
    finally:
        os.unlink(temp)


async def main(a):
    if a.command == 'doctor':
        report = doctor(a.socket, a.codex)
        if a.output:
            save_new(a.output, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    if a.output.exists() or a.output.with_suffix(a.output.suffix + '.attempt.json').exists():
        raise LocalError('Existing result/attempt: recover it; use a new output only for a new authorized call')
    if not a.thread:
        raise LocalError('Pass --thread for the existing owning chat (or CODEX_THREAD_ID). ' + RECOVERY)
    arguments = json.loads(a.arguments.read_text()) if a.arguments else None
    # Persist before dispatch. An unfinished attempt is ambiguous, not permission
    # to generate again. Provider results/task IDs are saved immediately below.
    attempt = a.output.with_suffix(a.output.suffix + '.attempt.json')
    # Missing bridge/failed initialization occurs before an attempt marker, so it
    # cannot be mistaken for an ambiguously dispatched paid generation.
    async with OwnerRPC(a.socket, a.timeout, a.codex) as rpc:
        save_new(attempt, {'thread_id': a.thread, 'tool': a.tool, 'state': 'started',
                           'result': str(a.output), 'arguments_file': str(a.arguments) if a.arguments else None})
        result = await execute(rpc, a.thread, a.command, a.tool, arguments)
        save_new(a.output, result)
        if result.get('isError'):
            raise ManagedError('tool_error')
    print(a.output)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['doctor', 'list', 'call'])
    p.add_argument('tool', nargs='?')
    p.add_argument('--arguments', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--thread', default=os.environ.get('CODEX_THREAD_ID'))
    p.add_argument('--socket', type=Path, help='Existing owner control socket, if not the CLI default')
    p.add_argument('--codex', default='codex', help='Compatible CLI executable for a verified existing daemon endpoint')
    p.add_argument('--timeout', type=float, default=90)
    a = p.parse_args()
    if a.command != 'doctor' and not a.output:
        p.error('list/call need --output')
    if a.command == 'call' and (not a.tool or not a.arguments):
        p.error('call needs a tool and --arguments JSON file')
    try:
        asyncio.run(main(a))
    except ManagedError as e:
        suffix = (' Recover the saved provider task/result before any retry; the paid call may '
                  'have completed.' if e.code == 'ambiguous_mutation' else '')
        raise SystemExit(str(e) + suffix) from None
    except LocalError as e:
        raise SystemExit(str(e)) from None
    except Exception:
        raise SystemExit('Fish helper could not complete. Check local input/output and the existing '
                         'owner connection; no credentials or provider errors were logged. ' + RECOVERY) from None
