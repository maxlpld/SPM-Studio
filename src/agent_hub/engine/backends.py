"""Agent backends without Qt: Pi (RPC + approval gate), Claude Code / Codex (one process per turn), direct chat
(Ollama, LM Studio, llama.cpp, cloud APIs). Same signal surface and behaviour as the native backends
(``agent_hub.agents.pi_rpc``, ``agent_hub.agents.cli_agents``, ``agent_hub.core.DirectBackend``)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from ..agents import platform_util as pu
from ..agents.cli_events import AGENTS, CliEvents
from ..agents.rpc_events import RpcEvents
from ..agents.security import atomic_json, redact
from ..host import current as current_host
from .loop import Owner, Process, Signal, Worker


class _Base(Owner):
    text = Signal(str)
    log = Signal(str)
    error = Signal(str)
    settled = Signal()
    model = Signal(str)
    ready = Signal()
    status = Signal(str)
    stopped = Signal()
    activity = Signal(str)
    usage = Signal(dict)
    stats = Signal(dict)
    limits = Signal(dict)
    retext = Signal(str, str)       # (streamed, final): the end of the shown text is replaced
    approval = Signal(dict)
    route = Signal(str)


# ====================================================================== Claude Code / Codex
class CliBackend(_Base):
    def __init__(self, loop, agent, executable, workspace, state_file, *, roots, full, mcp_config='',
                 read_only=False, system_append=None):
        self.loop = loop
        self.agent = agent
        self.executable = executable
        self.workspace = Path(workspace).expanduser()
        self.state_file = Path(state_file)
        self.roots = [str(r) for r in roots]
        self.full = full
        self.read_only = read_only
        self.mcp_config = str(mcp_config)
        self.system_text = ''
        self.system_path = Path(system_append) if system_append else None
        if system_append:
            try:
                self.system_text = Path(system_append).read_text(encoding='utf8')
            except OSError:
                pass
        self.process = None
        self.pending = False
        self.current_model = ''
        self._buffer = bytearray()
        self._reducer = None
        self._had_error = False
        self._stderr_tail = ''
        self._aborting = False
        self._session = self._load_session()
        self.tier_args: list[str] = []           # 0.10: the model strength Auto chose for this request

    def _load_session(self) -> str:
        try:
            data = json.loads(self.state_file.read_text(encoding='utf8'))
            return str(data.get('session', '')) if data.get('agent') == self.agent else ''
        except (OSError, ValueError):
            return ''

    def _save_session(self, sid: str):
        if sid and sid != self._session:
            self._session = sid
            try:
                atomic_json(self.state_file, {'agent': self.agent, 'session': sid})
            except OSError:
                pass

    @property
    def running(self) -> bool:
        return bool(self.executable)

    def start(self):
        try:
            pu.resolve_command(self.executable)
        except (OSError, ValueError) as exc:
            self.error.emit(f"{AGENTS[self.agent]['label']} not found: {exc}")
            self.stopped.emit()
            return
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.log.emit(f"{AGENTS[self.agent]['label']} ready (uses its own sign-in; one process per message).")
        self.ready.emit()
        if self.agent == 'codex':
            self.model.emit('Codex · model from your Codex settings')

    def build(self) -> list[str]:
        if self.system_path is not None:            # 0.11: the context as it is now (settings may have changed)
            try:
                self.system_text = self.system_path.read_text(encoding='utf8')
            except OSError:
                pass
        if self.agent == 'claude-code':
            args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages']
            if self.read_only:
                args += ['--permission-mode', 'plan']
                if self.mcp_config:
                    args += ['--permission-prompt-tool', 'mcp__spmhub__approve', '--mcp-config', self.mcp_config]
            else:
                # full access is decided by the hub's policy on every request (never bypassPermissions)
                args += ['--permission-mode', 'acceptEdits' if self.full else 'default',
                         '--permission-prompt-tool', 'mcp__spmhub__approve', '--mcp-config', self.mcp_config]
            if not self.read_only:
                for d in self.roots:
                    args += ['--add-dir', d]
            allowed = list(current_host().agent_allowed_tools()) + list(getattr(self, 'research_allowed', []))
            if not self.read_only:
                allowed += ['Read', 'Glob', 'Grep', 'LS', 'WebFetch', 'WebSearch', 'TodoWrite']
            if allowed:
                args += ['--allowedTools', ','.join(dict.fromkeys(allowed))]
            if self._session:
                args += ['--resume', self._session]
            if self.system_text:
                args += ['--append-system-prompt', self.system_text]
            return args + list(self.tier_args)
        if self.read_only:
            extra = ['-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"']
        else:
            # Codex cannot ask during a run: its sandbox never has network access
            roots = list(self.roots) + ([str(Path.home())] if self.full else [])
            extra = ['-c', 'sandbox_mode="workspace-write"', '-c', 'approval_policy="never"',
                     '-c', 'sandbox_workspace_write.network_access=false',
                     '-c', 'sandbox_workspace_write.writable_roots=[' +
                     ','.join(json.dumps(d) for d in dict.fromkeys(roots)) + ']']
        extra = extra + list(self.tier_args) + list(getattr(self, 'research_args', []))
        if self._session:
            return ['exec', 'resume', self._session, '--json', '--skip-git-repo-check'] + extra + ['-']
        return ['exec', '--json', '--skip-git-repo-check'] + extra + ['-']

    def prompt(self, message: str):
        if self.pending:
            self.error.emit('Wait for the current reply or stop it.')
            return
        try:
            program, prefix = pu.resolve_command(self.executable)
        except (OSError, ValueError) as exc:
            self.error.emit(str(exc))
            self.settled.emit()
            return
        if self.agent == 'codex' and self.system_text and not self._session:
            message = '[Context — instructions for the assistant]\n' + self.system_text + '\n\n[User message]\n' + message
        env = pu.command_env()
        env['MCP_TOOL_TIMEOUT'] = str(24 * 3600 * 1000)          # the user may take time to answer
        self._buffer.clear()
        self._reducer = CliEvents(self.agent)
        self._had_error = False
        self._stderr_tail = ''
        self._aborting = False
        self.pending = True
        if self.process is not None:
            self.process.close()
        self.process = Process(self.loop)
        self.process.stdout.connect(self._output)
        self.process.stderr.connect(self._stderr)
        self.process.finished.connect(self._exit)
        self.process.failed.connect(self._failed)
        self.process.start(program, list(prefix) + self.build(), cwd=self.workspace, env=env,
                           stdin_data=message.encode('utf8'))            # never via argv

    def abort(self):
        if self.process is not None and self.process.running:
            self._aborting = True
            self.process.terminate()
            proc = self.process
            self.loop.call_later(2500, lambda: proc.kill(), owner=self)

    def shutdown(self):
        self.abort()
        self.close()

    def _output(self, data: bytes):
        self._buffer.extend(data)
        if len(self._buffer) > 8_000_000:
            self._buffer.clear()
            self.error.emit('Oversized agent output rejected')
            return
        while b'\n' in self._buffer:
            line, _, tail = self._buffer.partition(b'\n')
            self._buffer = bytearray(tail)
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line.decode('utf8'))
            except (UnicodeDecodeError, ValueError):
                self.log.emit(redact(line.decode('utf8', 'replace'))[:300])
                continue
            for kind, value in self._reducer.interpret(event) if isinstance(event, dict) else []:
                self._handle(kind, value)

    def _handle(self, kind, value):
        if kind in ('text', 'replace'):
            if value:
                self.text.emit(value)
        elif kind == 'session':
            self._save_session(value)
        elif kind == 'model':
            self.current_model = value
            self.model.emit(value)
        elif kind == 'activity':
            self.activity.emit(value)
            self.log.emit(value)
        elif kind == 'log':
            self.log.emit(redact(value))
        elif kind == 'error':
            self._had_error = True
            hint = ''
            if any(w in value.lower() for w in ('authentication', 'not logged in', 'login', 'unauthorized', 'api key')):
                hint = ' — sign in to the agent (it uses its own account), then try again.'
            self.error.emit(redact(value)[:600] + hint)
        elif kind == 'usage':
            self.usage.emit(dict(value))
        elif kind == 'limits':
            self.limits.emit(dict(value))

    def _stderr(self, data: bytes):
        text = data.decode('utf8', 'replace')
        if text.strip():
            self._stderr_tail = (self._stderr_tail + text)[-3000:]
            self.log.emit(redact(text[-1500:]))

    def _failed(self, message: str):
        if self.pending:
            self.error.emit(f"Could not start {AGENTS[self.agent]['label']}: {message}")
            self.pending = False
            self.settled.emit()

    def _exit(self, code: int):
        if self._buffer.strip():
            self._output(b'\n')
        if not self.pending:
            return
        self.pending = False
        if self._aborting:
            self.log.emit('Stopped.')
        elif code != 0 and not self._had_error:
            tail = self._stderr_tail.strip().splitlines()[-1:] or [f'exit code {code}']
            hint = ''
            if any(w in self._stderr_tail.lower() for w in ('login', 'log in', 'auth', 'unauthorized', 'api key')):
                hint = ' — sign in to the agent first (on the computer where the engine runs)'
            self.error.emit(f"{AGENTS[self.agent]['label']} stopped: {redact(tail[0])[:300]}{hint}")
        self.settled.emit()


# ====================================================================== Pi
def no_answer_text(problem: str, stderr_tail: str = '') -> str:
    """0.12: what a Pi turn that produced no text says (it stayed blank before)."""
    problem = redact(str(problem or '').strip())[:300]
    low = (problem + ' ' + str(stderr_tail or '')[-1500:]).lower()
    hint = ''
    if any(w in low for w in ('ollama', '11434', 'judge', 'econnrefused', 'connection refused')):
        hint = (" Pi's router could not reach its judge model (a local model that is not running?). "
                "Settings › Agents › Pi's router can check it and propose a setup that works.")
    elif any(w in low for w in ('model not found', 'unknown model', 'not supported', 'does not exist', '404')):
        hint = " A model in Pi's router setup is not available to your account. Settings › Agents › Pi's router can fix it."
    elif any(w in low for w in ('401', 'unauthor', 'login', 'expired', 'credential')):
        hint = ' Pi is not signed in to that account any more: run "pi", then /login.'
    return 'Pi finished without an answer' + (': ' + problem if problem else '.') + hint


class PiBackend(_Base):
    def __init__(self, loop, executable: str, workspace: Path, session: Path, *, session_id='default',
                 system_append=None, env=None, gate=None):
        self.loop = loop
        self.extra_env = dict(env or {})
        self.executable = executable
        self.workspace = Path(workspace).expanduser()
        self.session = Path(session).expanduser()
        self.session_id = session_id
        self.system_append = str(system_append) if system_append else ''
        self.gate = str(gate) if gate else ''
        self._context_pending = False
        self.process = None
        self._buffer = bytearray()
        self.reducer = RpcEvents()
        self.pending = False
        self.current_model = ''
        self._stopping = False
        self._seen_settled = False
        self._compat = 0
        self._stderr_tail = ''
        self._got_output = False
        self._hub_ready = False

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.running

    def start(self):
        if self.running:
            return
        try:
            program, prefix = pu.resolve_command(self.executable)
        except (OSError, ValueError) as exc:
            self.error.emit('Pi executable not usable: ' + str(exc))
            self.stopped.emit()
            return
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.session.mkdir(parents=True, exist_ok=True)
        env = pu.command_env(self.extra_env)
        args = list(prefix) + ['--mode', 'rpc', '--session-dir', str(self.session)]
        if self._compat < 1:
            args += ['--session-id', self.session_id, '--no-approve']
        if self.system_append and self._compat < 2:
            args += ['--append-system-prompt', self.system_append]
        self._context_pending = bool(self.system_append and self._compat >= 2)
        if self.gate:
            args += ['-e', self.gate]
        self._stopping = False
        if self.process is not None:
            self.process.close()
        self.process = Process(self.loop)
        self.process.started.connect(self._started)
        self.process.stdout.connect(self._output)
        self.process.stderr.connect(self._diagnostics)
        self.process.finished.connect(self._exit)
        self.process.failed.connect(lambda m: self.error.emit('Pi process error: ' + m))
        self.process.start(program, args, cwd=self.workspace, env=env)

    def _started(self):
        self.log.emit('Pi RPC started (your global Pi settings are not modified).')
        self.ready.emit()
        self.command('get_state')

    def command(self, kind: str, **kwargs):
        if not self.running:
            self.error.emit('Pi RPC is not connected.')
            return None
        id_ = 'hub-' + uuid.uuid4().hex[:12]
        self.process.write(json.dumps({'id': id_, 'type': kind, **kwargs}, ensure_ascii=False).encode('utf8') + b'\n')
        return id_

    def prompt(self, message):
        if self.pending:
            self.error.emit('Wait for the current agent reply or cancel it.')
            return
        if not self.running:
            self.error.emit('Pi RPC has not started.')
            return
        self.pending = True
        self._turn_text = False                 # 0.12: a turn without any text says why instead of staying blank
        self._turn_problem = ''
        if self._context_pending:
            try:
                context = Path(self.system_append).read_text(encoding='utf8')
                message = '[Context — instructions for the assistant]\n' + context + '\n\n[User message]\n' + message
            except OSError:
                pass
            self._context_pending = False
        self.command('prompt', message=message)

    def abort(self):
        if self.running:
            self.command('clear_queue')
            self.command('abort')

    def answer(self, request_id, ok: bool):
        if request_id is not None and self.running:
            self.process.write(json.dumps({'type': 'extension_ui_response', 'id': request_id,
                                           'confirmed': bool(ok)}).encode('utf8') + b'\n')

    def _output(self, data: bytes):
        self._got_output = True
        self._buffer.extend(data)
        if len(self._buffer) > 8_000_000:
            self._buffer.clear()
            self.error.emit('Oversized Pi protocol record rejected')
            return
        while b'\n' in self._buffer:
            line, _, tail = self._buffer.partition(b'\n')
            self._buffer = bytearray(tail)
            if len(line) > 2_000_000:
                self.error.emit('Large Pi RPC event rejected')
                continue
            try:
                event = json.loads(line.rstrip(b'\r').decode('utf8'))
            except (UnicodeDecodeError, ValueError):
                self.log.emit('Invalid Pi RPC record ignored')
                continue
            self._hub_event(event)

    def _hub_event(self, event):
        typ = event.get('type')
        if typ == 'extension_ui_request' and event.get('method') == 'confirm':
            if event.get('title') == 'spm-hub-approval':
                try:
                    payload = json.loads(event.get('message') or '{}')
                except ValueError:
                    payload = {}
                self.approval.emit({'id': event.get('id'), 'tool': str(payload.get('tool', '')),
                                    'input': payload.get('input') if isinstance(payload.get('input'), dict) else {}})
            else:
                self.approval.emit({'id': event.get('id'), 'tool': 'pi-extension',
                                    'input': {'title': str(event.get('title', '')),
                                              'message': str(event.get('message', ''))}})
            return
        if typ == 'message_end':
            message = event.get('message') or {}
            if message.get('role') == 'assistant':
                u = message.get('usage') or {}
                if isinstance(u, dict) and (u.get('input') or u.get('output')):
                    cost = u.get('cost') if isinstance(u.get('cost'), dict) else {}
                    self.usage.emit({'input_tokens': int(u.get('input') or 0),
                                     'output_tokens': int(u.get('output') or 0),
                                     'cached_tokens': int(u.get('cacheRead') or 0),
                                     'cost_usd': cost.get('total'), 'source': 'reported by Pi'})
                if message.get('model'):
                    self.route.emit('answered by ' + f"{message.get('provider', '')}/{message['model']}".strip('/'))
        if typ == 'extension_ui_request' and event.get('method') in ('setStatus', 'notify', 'setWidget'):
            text = event.get('statusText') or event.get('message') or event.get('text')
            if text and any(w in str(text).lower() for w in ('route', 'fast', 'smart', 'judge', 'tier')):
                self.route.emit(str(text)[:160])
        self._handle(event)

    def _handle(self, event):
        result = self.reducer.interpret(event)
        if result is None:
            return
        kind, value = result
        if kind == 'text':
            self._turn_text = self._turn_text or bool(str(value).strip())
            self.text.emit(value)
        elif kind == 'replace':
            self._turn_text = self._turn_text or bool(str(value[1]).strip())
            self.retext.emit(*value)
        elif kind == 'log' and value.startswith('Model: '):
            self._turn_problem = value[len('Model: '):]
            self.log.emit(redact(value))
        elif kind == 'log' and value.startswith(('Running tool', 'Tool finished')):
            self.activity.emit(value)
            self.log.emit(value)
        elif kind == 'log':
            self.log.emit(redact(value))
        elif kind == 'error':
            self.error.emit(redact(value))
            if event.get('command') == 'prompt':
                self.pending = False
                self.settled.emit()
        elif kind == 'done':
            if value == 'agent_settled':
                self._seen_settled = True
            elif value == 'agent_end' and self._seen_settled:
                return
            if not self.pending:
                return
            self.pending = False
            if not getattr(self, '_turn_text', True):
                self.error.emit(no_answer_text(getattr(self, '_turn_problem', ''), self._stderr_tail))
            self.command('get_state')
            self.settled.emit()
        elif kind == 'model':
            provider, model = value
            self.current_model = (provider + '/' if provider else '') + model
            self.model.emit(self.current_model)
        elif kind == 'extension_dialog':
            if event.get('id') is not None and self.running:
                self.process.write(json.dumps({'type': 'extension_ui_response', 'id': event['id'],
                                               'cancelled': True}).encode('utf8') + b'\n')
            self.log.emit('Pi extension asked for ' + str(event.get('method', 'input')) + ' — declined.')
            self._turn_problem = self._turn_problem if getattr(self, '_turn_problem', '') else \
                ('a Pi extension asked a question Mona cannot answer (' + str(event.get('title') or
                                                                               event.get('method', 'input'))[:80] + ')')
        elif kind == 'status':
            self.status.emit(redact(value)[:300])

    def _diagnostics(self, data: bytes):
        text = data.decode('utf8', errors='replace')
        if text.strip():
            self._stderr_tail = (self._stderr_tail + text)[-4000:]
            self.log.emit(redact(text[-2500:]))

    def _exit(self, code: int):
        if self.pending:
            self.pending = False
            self.settled.emit()
        tail = self._stderr_tail.lower()
        if (not self._stopping and self._compat < 2 and not self._got_output and code != 0
                and ('unknown' in tail or 'unrecognized' in tail or 'invalid option' in tail)):
            self._compat += 1
            self._stderr_tail = ''
            self.log.emit('Pi rejected an option; retrying in compatibility mode.')
            self.loop.call_later(200, self.start, owner=self)
            return
        if not self._stopping:
            self.error.emit(f'Pi stopped (exit code {code}). Use Reconnect.')
            self.stopped.emit()

    def shutdown(self):
        self._stopping = True
        if self.running:
            self.process.close_write()
            self.process.terminate()
            proc = self.process
            self.loop.call_later(2500, proc.kill)
        self.close()


# ====================================================================== direct chat
def direct_chat(backend: dict, messages: list[dict], on_text, cancelled) -> dict:
    b = backend
    if b['kind'] == 'ollama' or b.get('wire') == 'ollama':
        from ..agents import ollama
        result = ollama.chat(b['model'], messages, b.get('base') or ollama.OLLAMA_URL, on_text=on_text,
                             cancelled=cancelled)
        result['usage'] = {'input_tokens': result['stats']['prompt_tokens'],
                           'output_tokens': result['stats']['output_tokens'], 'source': 'reported by Ollama'}
        return result
    from ..agents.providers import request_chat_full
    from .. import settings_store as ss
    from ..agents.security import CredentialStore
    conn = b.get('connection') or {'provider': b['provider'], 'id': ''}
    key = ss.api_key(conn) if conn.get('id') else CredentialStore().get(b['provider'])
    wire = b.get('wire') or ('openai' if b['provider'] not in ('anthropic', 'gemini') else b['provider'])
    provider = wire if wire in ('anthropic', 'gemini') else (
        b['provider'] if b['provider'] in ('openai', 'openrouter') else 'custom')
    base = b.get('base') or ss.PROVIDERS.get(b['provider'], {}).get('base', '')
    result = request_chat_full(provider, b['model'], messages, key or 'local', base, timeout=300)
    result['stats'] = {}
    return result


class DirectBackend(_Base):
    """Local model or direct API: chat only, same signals as the agents."""
    chat_function = staticmethod(direct_chat)

    def __init__(self, loop, backend: dict):
        self.loop = loop
        self.backend = backend
        self.worker = None
        self.pending = False
        self.running = True
        self._streamed = False

    def start(self):
        self.ready.emit()
        self.model.emit(self.backend.get('model', ''))

    def prompt_messages(self, messages: list[dict]):
        self.pending = True
        self._streamed = False
        state = {'cancelled': False}
        self._state = state

        def chunk(piece, st=state):
            if not st['cancelled']:
                self.loop.call_soon(self._chunk, piece, owner=self)

        def work(st=state):
            return self.chat_function(self.backend, list(messages), chunk, lambda: st['cancelled'])
        self.worker = Worker(self.loop, work, self._answer, self._failed)

    def _chunk(self, piece):
        if self.pending:
            self._streamed = True
            self.text.emit(piece)

    def _answer(self, result):
        if not self.pending:
            return
        self.pending = False
        if not self._streamed:
            self.text.emit(result.get('text', ''))
        if result.get('model'):
            self.model.emit(result['model'])
        if result.get('usage'):
            self.usage.emit(result['usage'])
        if result.get('stats'):
            self.stats.emit(result['stats'])
        if result.get('ratelimit'):
            self.limits.emit({'group': 'api', 'headers': result['ratelimit'], 'account': self.backend.get('provider', ''),
                              'source': 'reported by the provider API (rate-limit headers)'})
        self.settled.emit()

    def _failed(self, exc):
        if not self.pending:
            return
        self.pending = False
        self.error.emit(redact(str(exc))[:600])
        self.settled.emit()

    def abort(self):
        if getattr(self, '_state', None):
            self._state['cancelled'] = True
        if self.pending:
            self.pending = False
            self.log.emit('Stopped.')
            self.settled.emit()

    def shutdown(self):
        self.abort()
        self.close()


def tier_args(kind: str, tier: str, conf: dict) -> list[str]:
    """0.10: command-line options for the strength Auto chose ("fast" for short requests, "smart" for development
    tasks), from Settings › Routing. Empty when the setting is empty or the user picked the model themselves."""
    import re
    if not tier or not conf.get('auto_tiers', True):
        return []
    if kind == 'claude-code':
        model = str(conf.get(f'{tier}_model_claude') or '').strip()
        return ['--model', model] if re.fullmatch(r'[A-Za-z0-9._\-\[\]]{1,60}', model) else []
    if kind == 'codex':
        effort = str(conf.get(f'{tier}_effort_codex') or '').strip().lower()
        return ['-c', f'model_reasoning_effort="{effort}"'] if effort in ('minimal', 'low', 'medium', 'high') else []
    return []
