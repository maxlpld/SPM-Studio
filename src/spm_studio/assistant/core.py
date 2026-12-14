"""The engine of the AI panel (Qt, no widgets): one ``ChatRun`` per open chat, permissions, usage.

It lives outside every view: the docked panel and its detached window show the same ``AssistantCore``, and moving
the panel never touches a running answer. Several chats run at the same time, each with the account, the model and
the effort chosen in its message box — nothing is chosen or changed automatically.
"""
from __future__ import annotations

import json
import secrets
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcessEnvironment, QThread, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer

from . import accounts as acc
from . import models as model_lists
from . import policy, projects, usage_refresh
from .limits import Limits, from_claude, from_codex, from_headers
from .store import Store
from .textsafe import merge_final, plain
from .usage import Ledger

HERE = Path(__file__).resolve().parent
MCP = HERE / 'approval_mcp.py'
ACTIVE = ('running', 'approval')
GROUP_LABELS = {'anthropic': 'Claude account', 'openai': 'ChatGPT account', 'local': 'this computer',
                'api': 'API key'}


# ====================================================================== approval socket
class ApprovalServer(QObject):
    """127.0.0.1 socket for approval_mcp.py (the Claude agent's permission questions). One JSON line in, one JSON
    line out; a one-time token per process authenticates the caller."""
    request = Signal(str, str, dict, object)          # chat id, tool, input, reply(decision: dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.token = secrets.token_hex(16)
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self._accept)
        self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0)

    @property
    def port(self) -> int:
        return int(self.server.serverPort())

    def _accept(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.setProperty('buffer', b'')
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read(self, sock):
        data = bytes(sock.property('buffer') or b'') + bytes(sock.readAll())
        if len(data) > 2_000_000:
            sock.abort()
            return
        sock.setProperty('buffer', data)
        if b'\n' not in data:
            return
        line = data.split(b'\n', 1)[0]
        try:
            msg = json.loads(line.decode('utf8'))
        except ValueError:
            sock.abort()
            return
        if not secrets.compare_digest(str(msg.get('token', '')), self.token):
            sock.write(b'{"behavior":"deny","message":"bad token"}\n')
            sock.disconnectFromHost()
            return
        state = {'done': False}

        def reply(decision: dict, s=sock, st=state):
            if st['done']:
                return
            st['done'] = True
            try:
                s.write((json.dumps(decision) + '\n').encode('utf8'))
                s.flush()
                s.disconnectFromHost()
            except RuntimeError:
                pass
        tool_input = msg.get('input') if isinstance(msg.get('input'), dict) else {}
        self.request.emit(str(msg.get('chat', '')), str(msg.get('tool', '')), tool_input, reply)


# ====================================================================== backends
def _cli_class():
    from spm_studio.ai import platform_util as pu
    from .agents.cli_agents import CliAgentBackend
    from .agents.cli_events import CliEvents

    class CliBackend(CliAgentBackend):
        """One account signed in with the browser: a turn of its command-line agent, in the project's folder, with
        the model and the effort the user chose and SPM Studio's permission rules."""

        def __init__(self, agent, executable, workspace, state_file, *, roots, full, mcp_config='', model='',
                     effort='', system_append=None, parent=None):
            super().__init__(agent, executable, workspace, state_file, True, system_append=system_append,
                             parent=parent)
            self.roots = [str(r) for r in roots]
            self.full = full
            self.mcp_config = str(mcp_config)
            self.model_id = str(model or '')
            self.effort = str(effort or '')

        def build(self) -> list[str]:
            if self.agent == 'claude-code':
                # Every change outside the project and every command that is not plainly harmless comes to the
                # user as a question (the permission tool); never bypassPermissions.
                args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
                        '--permission-mode', 'acceptEdits' if self.full else 'default',
                        '--permission-prompt-tool', 'mcp__spmstudio__approve', '--mcp-config', self.mcp_config]
                if self.model_id and self.model_id != 'default':
                    args += ['--model', self.model_id]
                if self.effort:
                    args += ['--effort', self.effort]
                for d in self.roots:
                    args += ['--add-dir', d]
                args += ['--allowedTools', 'Read,Glob,Grep,LS,WebFetch,WebSearch,TodoWrite']
                if self._session:
                    args += ['--resume', self._session]
                if self.system_text:
                    args += ['--append-system-prompt', self.system_text]
                return args
            # The ChatGPT agent cannot ask during a turn: it writes only inside the project's folder (and the
            # folders the user added), and never has network access from its sandbox.
            roots = list(self.roots) + ([str(Path.home())] if self.full else [])
            extra = ['-c', 'sandbox_mode="workspace-write"', '-c', 'approval_policy="never"',
                     '-c', 'sandbox_workspace_write.network_access=false',
                     '-c', 'sandbox_workspace_write.writable_roots=[' +
                     ','.join(json.dumps(d) for d in dict.fromkeys(roots)) + ']']
            if self.model_id and self.model_id != 'default':
                extra += ['-m', self.model_id]
            if self.effort:
                extra += ['-c', f'model_reasoning_effort="{self.effort}"']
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
                self.error.emit('The program of this account cannot be started: ' + str(exc))
                self.settled.emit()
                return
            if self.agent == 'codex' and self.system_text and not self._session:
                message = ('[Context — instructions for the assistant]\n' + self.system_text +
                           '\n\n[User message]\n' + message)
            env = QProcessEnvironment.systemEnvironment()
            for key, value in pu.command_env().items():
                if key == 'PATH':
                    env.insert(key, value)
            env.insert('MCP_TOOL_TIMEOUT', str(24 * 3600 * 1000))      # the user may take time to answer
            self.process.setProcessEnvironment(env)
            self.process.setWorkingDirectory(str(self.workspace))
            self.process.setProgram(program)
            self.process.setArguments(list(prefix) + self.build())
            self._buffer.clear()
            self._reducer = CliEvents(self.agent)
            self._had_error = False
            self._finished_turn = False
            self._stderr_tail = ''
            self._aborting = False
            self.pending = True
            self._message = message.encode('utf8')
            self.process.start()
    return CliBackend


class _DirectWorker(QThread):
    chunk = Signal(str)
    answer = Signal(dict)
    failed = Signal(str)

    def __init__(self, account: dict, model: str, effort: str, messages: list[dict], parent=None):
        super().__init__(parent)
        self.account = dict(account)
        self.model = model
        self.effort = effort
        self.messages = list(messages)
        self.cancelled = False

    def run(self):
        a = self.account
        try:
            if a.get('wire') == 'ollama':
                from .agents import ollama
                result = ollama.chat(self.model, self.messages, a.get('base') or ollama.OLLAMA_URL,
                                     on_text=self.chunk.emit, cancelled=lambda: self.cancelled)
                result['usage'] = {'input_tokens': result['stats']['prompt_tokens'],
                                   'output_tokens': result['stats']['output_tokens'],
                                   'source': 'reported by the local server'}
            else:
                from .agents.providers import request_chat_full
                wire = a.get('wire', 'openai')
                provider = wire if wire in ('anthropic', 'gemini') else (
                    a['provider'] if a['provider'] in ('openai', 'openrouter') else 'custom')
                key = acc.api_key(a.get('connection') or {})
                extra = {'reasoning_effort': self.effort} if self.effort and wire == 'openai' else None
                result = request_chat_full(provider, self.model, self.messages, key or 'local', a.get('base', ''),
                                           timeout=600, max_tokens=16000, extra=extra)
                result['stats'] = {}
            if not self.cancelled:
                self.answer.emit(result)
        except Exception as exc:
            if not self.cancelled:
                from .agents.security import redact
                self.failed.emit(redact(str(exc))[:600])


class DirectBackend(QObject):
    """A cloud AI with an API key or a local AI: it answers in the chat (same signals as the agents)."""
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

    def __init__(self, account: dict, model: str, effort: str = '', parent=None):
        super().__init__(parent)
        self.account = account
        self.model_id = model
        self.effort = effort
        self.worker = None
        self.pending = False
        self.running = True
        self._streamed = False

    def start(self):
        self.ready.emit()

    def prompt_messages(self, messages: list[dict]):
        self.pending = True
        self._streamed = False
        self.worker = _DirectWorker(self.account, self.model_id, self.effort, messages, self)
        self.worker.chunk.connect(self._chunk)
        self.worker.answer.connect(self._answer)
        self.worker.failed.connect(self._failed)
        self.worker.start()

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
            self.limits.emit({'group': 'api', 'headers': result['ratelimit'],
                              'account': self.account.get('provider', ''),
                              'source': 'reported by the provider API (rate-limit headers)'})
        self.settled.emit()

    def _failed(self, reason):
        if not self.pending:
            return
        self.pending = False
        self.error.emit(reason)
        self.settled.emit()

    def abort(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancelled = True
        if self.pending:
            self.pending = False
            self.log.emit('Stopped.')
            self.settled.emit()

    def shutdown(self):
        self.abort()
        if self.worker is not None:
            self.worker.wait(2000)


def recap(messages: list[dict], limit_chars: int = 9000) -> str:
    """The conversation so far, for an account that did not see it (the user switched in this chat)."""
    kept, size = [], 0
    for m in reversed([m for m in messages if m.get('role') in ('user', 'assistant')]):
        text = m['content'].strip()
        if len(text) > 2500:
            text = text[:2500] + ' […]'
        size += len(text)
        if size > limit_chars and kept:
            break
        kept.append(('User' if m['role'] == 'user' else 'Assistant') + ': ' + text)
    if not kept:
        return ''
    return ('[Conversation so far in this chat, answered by another model — continue from it]\n' +
            '\n\n'.join(reversed(kept)) + '\n[End of the conversation so far]\n\n')


# ====================================================================== one chat
class ChatRun(QObject):
    delta = Signal(str)                 # streamed text
    finished = Signal()                 # the turn ended (chat saved)
    stateChanged = Signal(str)          # idle · running · approval · done · error
    approvalAsked = Signal(dict)        # {'title', 'detail', 'tool', 'rule'}
    info = Signal(str)                  # one line under the chat header
    modelChanged = Signal(str)
    activity = Signal(str)
    filesOffered = Signal(list)         # [(relative path, content)] an API answer wrote for the project folder

    def __init__(self, core: 'AssistantCore', chat_id: str):
        super().__init__(core)
        self.core = core
        self.chat_id = chat_id
        self.backend = None
        self.backend_info = None
        self.state = 'idle'
        self.partial = ''
        self.error_text = ''
        self.approvals: list[dict] = []
        self.started_at = 0.0
        self.unread = False
        self.turn = {}
        self.offered: list[tuple[str, str]] = []
        self._signature = None
        self._talking = False

    # ---- state
    def set_state(self, state: str):
        if state != self.state:
            self.state = state
            self.stateChanged.emit(state)
            self.core.stateChanged.emit(self.chat_id, state)

    @property
    def busy(self) -> bool:
        return self.state in ACTIVE

    @property
    def chat(self) -> dict:
        return self.core.store.get_chat(self.chat_id) or {}

    def project(self) -> dict | None:
        chat = self.chat
        return self.core.store.project(chat.get('project', '')) if chat.get('project') else None

    # ---- sending
    def send(self, text: str):
        if self.core.store.get_chat(self.chat_id) is None or self.busy:
            return
        self.core.store.add_message(self.chat_id, 'user', text)
        self.core.chatsChanged.emit()
        self.begin()

    def regenerate(self):
        if self.busy:
            return
        if self.core.store.drop_last_reply(self.chat_id):
            self.core.chatsChanged.emit()
            self.begin()

    @staticmethod
    def _instructions(project, tools: bool, label: str) -> str:
        """What the AI is told before the conversation, plus what an installed extension adds."""
        from .host import current
        text = projects.instructions(project, tools, label)
        extra = current().extra_instructions()
        return text + ('\n\n' + extra if extra else '')

    def begin(self):
        chat = self.core.store.get_chat(self.chat_id)
        if chat is None:
            return
        key = chat.get('backend', '')
        info = acc.find(self.core.backends, key)
        if info is None:
            self._fail('No AI is chosen for this chat: pick one in the message box (or connect one first).'
                       if not key else 'The AI of this chat is not connected any more: pick another one in the '
                       'message box.')
            return
        if not info.get('ready', True):
            self._fail(f"{info['label']}: {info.get('ready_note') or 'not ready'}. Open Connections to finish.")
            return
        model = chat.get('model') or model_lists.default_model(key)
        effort = chat.get('effort') or ''
        listed = model_lists.find(key, model) if model else None
        if effort and listed is not None and listed['efforts'] and effort not in listed['efforts']:
            effort = ''                               # this model does not offer that level: its own default
        if info['kind'] == 'api' and not model:
            self._fail(f"{info['label']} has not listed its models yet: open the model list of the message box "
                       'and choose one.')
            return
        project = self.project()
        workspace = projects.workspace_for(project)
        conf = self.core.conf
        roots = policy.allowed_roots(conf, [], workspace)
        messages = chat['messages']
        text = messages[-1]['content'] if messages and messages[-1]['role'] == 'user' else ''
        if not text:
            return
        seen = int((chat.get('seen_by') or {}).get(key, 0))
        missed = messages[seen:-1]
        signature = (key, model, effort, bool(conf.get('full_access')), tuple(str(r) for r in roots), str(workspace))
        if self.backend is None or self._signature != signature:
            try:
                self._make_backend(info, model, effort, workspace, roots, project)
            except OSError as exc:
                self._fail('The chat could not be prepared: ' + str(exc))
                return
            self._signature = signature
        self.backend_info = info
        self.partial = ''
        self.error_text = ''
        self.offered = []
        self.started_at = time.monotonic()
        named = (listed or {}).get('name') or model
        self.turn = {'usage': {}, 'stats': {}, 'model': '', 'prompt': text, 'chosen': named, 'effort': effort}
        self._talking = False
        self.set_state('running')
        self.modelChanged.emit(f"{info['label']} · {named}" if named else info['label'])
        chat['last_backend'] = key
        self.core.store.save_chat(chat)
        self.core.remember_choice(key, chat.get('model', ''), chat.get('effort', ''))
        if info['kind'] == 'api':
            preamble = self._instructions(project, False, info['label'])
            history = [{'role': 'user', 'content': '[Instructions for this conversation]\n' + preamble},
                       {'role': 'assistant', 'content': 'Understood.'}]
            history += [{'role': m['role'], 'content': m['content']} for m in messages
                        if m['role'] in ('user', 'assistant')][-22:]
            self.backend.prompt_messages(history)
            return
        self.backend.prompt((recap(missed) if missed else '') + text)

    def _make_backend(self, info: dict, model: str, effort: str, workspace: Path, roots, project):
        self._drop_backend()
        conf = self.core.conf
        sessions = self.core.root / 'sessions'
        sessions.mkdir(parents=True, exist_ok=True)
        if info['kind'] in ('claude-code', 'codex'):
            context = self.core.root / 'context'
            context.mkdir(parents=True, exist_ok=True)
            context_file = context / f'{self.chat_id}.md'
            context_file.write_text(self._instructions(project, True, info['label']), encoding='utf8')
            mcp_config = self.core.mcp_config(self.chat_id) if info['kind'] == 'claude-code' else ''
            Path(workspace).mkdir(parents=True, exist_ok=True)
            backend = _cli_class()(info['kind'], info['executable'], workspace,
                                   sessions / f"{info['kind']}-{self.chat_id}.json", roots=roots,
                                   full=bool(conf.get('full_access')), mcp_config=mcp_config, model=model,
                                   effort=effort, system_append=context_file, parent=self)
            backend.limits.connect(lambda payload, g=info['group']: self.core.record_limits(dict(payload, group=g)))
        else:
            backend = DirectBackend(info, model, effort, self)
            backend.stats.connect(lambda s: self.turn.__setitem__('stats', dict(s)))
            backend.limits.connect(self.core.record_limits)
        backend.usage.connect(self._usage)
        backend.text.connect(self._text)
        if hasattr(backend, 'retext'):
            backend.retext.connect(self._retext)
        backend.error.connect(self._error)
        backend.settled.connect(self._settled)
        backend.model.connect(self._model)
        backend.activity.connect(self._activity)
        backend.status.connect(lambda text: self.info.emit(plain(text, 300)) if plain(text) else None)
        backend.stopped.connect(self._stopped)
        self.backend = backend
        backend.start()

    def _drop_backend(self):
        if self.backend is not None:
            try:
                self.backend.shutdown()
            except RuntimeError:
                pass
            self.backend.deleteLater()
            self.backend = None

    # ---- backend events
    def _text(self, part: str):
        self._talking = True
        self.partial += part
        if len(self.partial) > 400_000:
            self.partial = self.partial[-400_000:]
        self.delta.emit(part)

    def _retext(self, streamed: str, final: str):
        """A message ended: its streamed text is replaced by its final text (never appended twice)."""
        self.partial = merge_final(self.partial, streamed, final)
        self.delta.emit('')                         # views re-render from ``partial``

    def _model(self, m: str):
        m = plain(m, 120)
        if m:
            self.turn['model'] = m

    def _activity(self, text: str):
        text = plain(text, 300)
        if not text:
            return
        self._talking = False
        self.turn.setdefault('activity', []).append(text[:160])
        self.turn['activity'] = self.turn['activity'][-40:]
        self.activity.emit(text)

    def _usage(self, u: dict):
        total = self.turn.setdefault('usage', {})
        for k in ('input_tokens', 'output_tokens', 'cached_tokens', 'cache_write_tokens'):
            if u.get(k) is not None:
                total[k] = int(total.get(k, 0)) + int(u[k] or 0)
        if u.get('cost_usd') is not None:
            total['cost_usd'] = round(float(total.get('cost_usd') or 0) + float(u['cost_usd']), 6)
        if u.get('source'):
            total['source'] = u['source']

    def _error(self, message: str):
        self.error_text = str(message)[:800]
        self.info.emit('Error: ' + self.error_text)

    def _stopped(self):
        if self.busy:
            self._fail(self.error_text or 'The AI stopped.')

    def _fail(self, reason: str):
        self.error_text = reason
        self.core.store.add_message(self.chat_id, 'note', 'Error: ' + reason)
        self.set_state('error')
        self.finished.emit()
        self.core.chatsChanged.emit()

    def _meta(self) -> dict:
        info = self.backend_info or {}
        duration = round(time.monotonic() - self.started_at, 1) if self.started_at else None
        meta = {'model': info.get('label', ''), 'backend': info.get('key', ''), 'group': info.get('group', ''),
                'account': info.get('label') or GROUP_LABELS.get(info.get('group', ''), ''),
                'actual_model': self.turn.get('model') or self.turn.get('chosen', ''),
                'chosen_model': self.turn.get('chosen', ''), 'effort': self.turn.get('effort', ''),
                'local': info.get('group') == 'local', 'duration_s': duration,
                'activity': list(self.turn.get('activity', []))[-20:]}
        usage = dict(self.turn.get('usage') or {})
        if usage.get('input_tokens') or usage.get('output_tokens'):
            meta['usage'] = usage
        if self.turn.get('stats'):
            meta['stats'] = self.turn['stats']
        return meta

    def _settled(self):
        if not self.busy:
            return
        text = self.partial.strip()
        chat = self.core.store.get_chat(self.chat_id)
        info = self.backend_info or {}
        key = info.get('key', '')
        meta = self._meta()
        if text:
            self.core.store.add_message(self.chat_id, 'assistant', text, **meta)
        elif self.error_text:
            self.core.store.add_message(self.chat_id, 'note', 'Error: ' + self.error_text)
        try:
            self.core.ledger.record(chat=self.chat_id, project=(chat or {}).get('project', ''), backend=key,
                                    group=info.get('group', ''), account=meta['account'],
                                    model=meta['actual_model'] or meta['model'], usage=meta.get('usage'),
                                    prompt_text=self.turn.get('prompt', ''), reply_text=text,
                                    duration_s=meta['duration_s'], mode='normal', stats=meta.get('stats'))
            self.core.usageChanged.emit()
        except OSError:
            pass
        chat = self.core.store.get_chat(self.chat_id)
        if chat is not None:
            chat.setdefault('seen_by', {})[key] = len(chat['messages'])
            self.core.store.save_chat(chat)
        self.partial = ''
        for request in list(self.approvals):        # the turn is over: nothing is waiting any more
            self._answer(request, False, silent=True)
        self.approvals.clear()
        self.unread = True
        self.set_state('error' if (self.error_text and not text) else 'done')
        self.finished.emit()
        self.core.chatsChanged.emit()
        if info.get('group') == 'openai':           # the ChatGPT agent wrote its limits to its own log
            self.core.refresh_usage('openai')
        if text and not info.get('tools'):
            files = projects.file_blocks(text)
            if files:
                self.offered = files
                self.filesOffered.emit(files)

    def save_offered(self) -> tuple[list, list, Path | None]:
        """Saves the files of the last API answer into the project's folder. ``(written, refused, folder)``."""
        folder = projects.folder_of(self.project())
        files, self.offered = self.offered, []
        if folder is None or not files:
            return [], [p for p, _ in files], folder
        written, refused = projects.save_files(folder, files)
        note = f"Saved in {folder}: " + ', '.join(str(p.relative_to(folder)) for p in written) if written else ''
        if refused:
            note += ('; ' if note else '') + 'not saved (outside the project folder): ' + ', '.join(refused)
        if note:
            self.core.store.add_message(self.chat_id, 'note', note)
            self.core.chatsChanged.emit()
        return written, refused, folder

    def stop(self):
        if self.backend is not None and self.busy:
            for request in list(self.approvals):
                self._answer(request, False, silent=True)
            self.approvals.clear()
            self.backend.abort()

    def shutdown(self):
        self._drop_backend()

    # ---- permissions
    def ask(self, tool: str, tool_input: dict, reply):
        conf = self.core.conf
        workspace = projects.workspace_for(self.project())
        roots = policy.allowed_roots(conf, [], workspace)
        verdict = policy.decide(tool, tool_input, conf, roots, cwd=workspace)
        if verdict == 'allow':
            reply({'behavior': 'allow'})
            return
        title, detail = policy.describe(tool, tool_input)
        outbound = policy.outbound(tool, tool_input)
        request = {'tool': tool, 'input': tool_input, 'reply': reply, 'title': title, 'detail': detail,
                   'outbound': outbound}
        self.approvals.append(request)
        self.set_state('approval')
        self.approvalAsked.emit({'title': title, 'detail': detail, 'tool': tool, 'outbound': outbound,
                                 'rule': policy.rule_for(tool, tool_input)})

    def answer_approval(self, choice: str):
        """'allow' · 'always' · 'deny' for the oldest waiting request."""
        if not self.approvals:
            return
        request = self.approvals.pop(0)
        if choice == 'always' and not request.get('outbound'):
            rule = policy.rule_for(request['tool'], request['input'])
            if rule:
                self.core.add_rule(rule)
        self._answer(request, choice in ('allow', 'always'))
        if self.approvals:
            nxt = self.approvals[0]
            self.approvalAsked.emit({'title': nxt['title'], 'detail': nxt['detail'], 'tool': nxt['tool'],
                                     'outbound': nxt.get('outbound', ''),
                                     'rule': policy.rule_for(nxt['tool'], nxt['input'])})
        elif self.state == 'approval':
            self.set_state('running')

    def _answer(self, request, ok: bool, silent=False):
        try:
            request['reply']({'behavior': 'allow'} if ok else
                             {'behavior': 'deny', 'message': 'The user denied this action.' if not silent else
                              'The turn ended before the user answered.'})
        except Exception:
            pass


class _Relay(QObject):
    """Carries a result from a worker thread to the GUI thread (queued signal)."""
    result = Signal(dict)


# ====================================================================== the engine
class AssistantCore(QObject):
    stateChanged = Signal(str, str)     # chat id, state
    chatsChanged = Signal()
    settingsChanged = Signal()
    backendsChanged = Signal()          # the connected accounts changed
    modelsChanged = Signal(str)         # the model list of one account was read again
    usageChanged = Signal()
    limitsChanged = Signal()            # provider-reported limits (5-hour and weekly windows, rate-limit headers)

    def __init__(self, root: Path | None = None, parent=None):
        super().__init__(parent)
        from .paths import data_dir
        self.root = Path(root) if root else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.root, defaults=projects.BUILTIN)
        self.store.restore_default_projects()
        self.ledger = Ledger(self.root)
        self.limits = Limits(self.root)
        self.conf = acc.load()
        self.runs: dict[str, ChatRun] = {}
        self.backends: list[dict] = []
        self._relays: list = []
        self._refreshing: set[str] = set()
        self.approval_server = ApprovalServer(self)
        self.approval_server.request.connect(self._mcp_request)
        self.refresh_backends()
        self.auto_refresh_usage()

    # ---- settings
    def save_settings(self, conf: dict):
        self.conf = dict(self.conf, **acc.save(conf))
        self.settingsChanged.emit()

    def add_rule(self, rule: dict):
        conf = dict(self.conf)
        rules = [r for r in conf.get('always_rules', []) if r != rule]
        conf['always_rules'] = rules + [rule]
        self.save_settings(conf)

    def remember_choice(self, account: str, model: str, effort: str):
        """A new chat starts with the account, model and effort of the last message (the user's own choice)."""
        last = {'account': account, 'model': model, 'effort': effort}
        if self.conf.get('last') != last:
            self.conf['last'] = last
            try:
                acc.save(self.conf)
            except OSError:
                pass

    # ---- accounts and their models
    def refresh_backends(self):
        self.conf = dict(self.conf, **{k: v for k, v in acc.load().items() if k in ('browser', 'connections')})
        self.backends = acc.detect(self.conf)
        self.backendsChanged.emit()
        self.refresh_models()

    def refresh_models(self, key: str = '', force: bool = False):
        """Reads the model lists again in the background (all the stale ones, or one account now)."""
        import os
        import threading
        if os.environ.get('SPM_ASSISTANT_NO_AUTO_REFRESH') and not force:
            return
        for account in list(self.backends):
            k = account['key']
            if (key and k != key) or k in self._refreshing or not account.get('ready', True):
                continue
            if not force and not model_lists.stale(k):
                continue
            self._refreshing.add(k)
            relay = _Relay(self)
            relay.result.connect(self._models_read)
            self._relays = self._relays[-12:] + [relay]

            def work(a=account, r=relay):
                found = model_lists.refresh(a)
                try:
                    r.result.emit({'key': a['key'], 'error': found.get('error', '')})
                except RuntimeError:
                    pass
            threading.Thread(target=work, name='models-' + k, daemon=True).start()

    def _models_read(self, result: dict):
        self._refreshing.discard(result.get('key', ''))
        self.modelsChanged.emit(result.get('key', ''))

    def models(self, key: str) -> list[dict]:
        return list(model_lists.cached(key).get('models') or [])

    def label(self, key: str) -> str:
        account = acc.find(self.backends, key)
        return account['label'] if account else key

    # ---- usage
    def record_limits(self, payload: dict):
        try:
            group = payload.get('group', '')
            if 'info' in payload:
                windows = from_claude(payload['info'])
            elif 'codex' in payload:
                windows = from_codex(payload['codex'])
            else:
                windows = from_headers(payload.get('headers') or {})
            if windows:
                self.limits.record(group if group != 'api' else 'api:' + payload.get('account', ''), windows,
                                   payload.get('source', 'reported by the provider'), payload.get('account', ''))
                self.limitsChanged.emit()
        except (OSError, TypeError, ValueError):
            pass

    def auto_refresh_usage(self) -> list[str]:
        """Rings older than 3 hours are read again in the background (can be turned off in Connections)."""
        try:
            return usage_refresh.auto_refresh(self.conf, self.limits, list(self.backends),
                                              on_done=self.limitsChanged.emit)
        except Exception:
            return []

    def refresh_usage(self, group: str, done=None):
        """Read one ring again in a background thread; ``done(result)`` is called on the GUI thread."""
        import threading
        backends = list(self.backends)
        relay = _Relay(self)
        if done:
            relay.result.connect(done)
        relay.result.connect(lambda _r: self.limitsChanged.emit())
        self._relays = self._relays[-12:] + [relay]

        def work():
            try:
                result = usage_refresh.refresh(group, self.limits, backends)
            except Exception as exc:
                result = {'ok': False, 'reason': str(exc)[:200], 'observed': None}
            try:
                relay.result.emit(result)
            except RuntimeError:
                pass
        threading.Thread(target=work, name='usage-refresh', daemon=True).start()

    # ---- chats
    def new_chat(self, project: str = '') -> dict:
        """A new chat with the account, model and effort of the last message (else the first connected account)."""
        last = self.conf.get('last') or {}
        account = last.get('account', '')
        model, effort = last.get('model', ''), last.get('effort', '')
        if acc.find(self.backends, account) is None:
            account = self.backends[0]['key'] if self.backends else ''
            model = effort = ''
        chat = self.store.new_chat(project=project, backend=account)
        if model or effort:
            self.store.set_meta(chat['id'], model=model, effort=effort)
        self.chatsChanged.emit()
        return self.store.get_chat(chat['id'])

    def mcp_config(self, chat_id: str) -> str:
        folder = self.root / 'context'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'mcp-{chat_id}.json'
        path.write_text(json.dumps({'mcpServers': {'spmstudio': {
            'type': 'stdio', 'command': sys.executable,
            'args': [str(MCP), '--port', str(self.approval_server.port), '--token', self.approval_server.token,
                     '--chat', chat_id]}}}), encoding='utf8')
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return str(path)

    def run_for(self, chat_id: str) -> ChatRun:
        run = self.runs.get(chat_id)
        if run is None:
            run = ChatRun(self, chat_id)
            self.runs[chat_id] = run
        return run

    def close_run(self, chat_id: str):
        run = self.runs.get(chat_id)
        if run is not None and not run.busy:
            run.shutdown()
            self.runs.pop(chat_id, None)
            run.deleteLater()

    def _mcp_request(self, chat_id: str, tool: str, tool_input: dict, reply):
        run = self.runs.get(chat_id)
        if run is None:
            reply({'behavior': 'deny', 'message': 'This chat is no longer open in SPM Studio.'})
            return
        run.ask(tool, tool_input, reply)

    def active_runs(self) -> list[ChatRun]:
        return [r for r in self.runs.values() if r.busy]

    def shutdown(self):
        for run in list(self.runs.values()):
            run.shutdown()
        self.runs.clear()
        self.approval_server.server.close()
