"""The engine: one ``Run`` per open chat, approvals any paired client can answer, queue, capacity, usage.

A Qt-free port of ``agent_hub.core`` (the native interface's engine, kept unchanged): the same scheduling,
brainstorming, approval and organizer-tool logic, with every change published as a numbered event. Runs belong to
the engine, never to a window; the run table is saved, so after a restart cut-off runs are shown as
"interrupted" with a Resume action.
"""
from __future__ import annotations

import json
import secrets
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

from .. import brainstorm
from .. import context as ctx
from .. import policy, scheduler
from .. import settings as hubsettings
from ..agents.security import atomic_json
from ..host import current as current_host
from ..textsafe import merge_final, plain
from .. import commands, mentions, usage_refresh
from ..limits import Limits, from_claude, from_codex, from_headers
from ..store import Store
from ..usage import Ledger
from . import backends as engine_backends
from .events import EventLog
from .loop import Owner, Worker, shared

HERE = Path(__file__).resolve().parents[1]
GATE = HERE / 'pi_gate' / 'spm-hub-gate.ts'
MCP = HERE / 'approval_mcp.py'
ACTIVE = ('running', 'approval')


# ====================================================================== approval socket (Claude Code MCP tool)
class ApprovalServer:
    """127.0.0.1 socket for approval_mcp.py. One JSON line in, one JSON line out; a one-time token per engine
    authenticates the caller. The request is decided on the engine loop (``on_request``)."""

    def __init__(self, loop, on_request):
        self.token = secrets.token_hex(16)
        server_self = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    line = self.rfile.readline(2_000_000)
                    msg = json.loads(line.decode('utf8'))
                except (OSError, ValueError):
                    return
                if not isinstance(msg, dict) or not secrets.compare_digest(str(msg.get('token', '')),
                                                                         server_self.token):
                    self.wfile.write(b'{"behavior":"deny","message":"bad token"}\n')
                    return
                done = threading.Event()
                box = {}

                def reply(decision: dict):
                    if not done.is_set():
                        box['decision'] = decision
                        done.set()
                tool_input = msg.get('input') if isinstance(msg.get('input'), dict) else {}
                loop.call_soon(on_request, str(msg.get('chat', '')), str(msg.get('tool', '')), tool_input, reply)
                done.wait(24 * 3600)
                try:
                    self.wfile.write((json.dumps(box.get('decision') or {'behavior': 'deny'}) + '\n').encode('utf8'))
                except OSError:
                    pass

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True
        self.server = Server(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True, name='approval-socket').start()

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def close(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except OSError:
            pass


def card_id() -> str:
    return secrets.token_hex(8)


# ====================================================================== one chat
SIGN_IN_ERRORS = ('no api key', 'api key not found', 'not logged in', 'please log in', 'login required',
                  '/login', 'invalid api key', 'authentication', 'unauthorized', 'not authenticated', 'oauth')


def sign_in_error(text: str) -> bool:
    low = str(text or '').lower()
    return any(k in low for k in SIGN_IN_ERRORS)


class Run(Owner):
    def __init__(self, engine: 'Engine', chat_id: str):
        self.engine = engine
        self.loop = engine.loop
        self.chat_id = chat_id
        self.backend = None
        self.backend_info = None
        self.state = 'idle'
        self.partial = ''
        self.error_text = ''
        self.info_text = ''
        self.model_text = ''
        self.pending_prompt = None
        self.pending_route = None
        self.pending_budget = None
        self.approvals: list[dict] = []
        self.started_at = 0.0
        self.turn = {}
        self.tool_calls = 0
        self.tool_rounds = 0
        self.tool_approvals: list[dict] = []
        self.cards: list[dict] = []
        self._workers = []
        self._access_sig = None
        self._talking = False
        self._saved_partial = 0.0

    def publish(self, event_type, /, **payload):
        return self.engine.events.publish(event_type, chat=self.chat_id, **payload)

    # ---- state
    def set_state(self, state: str):
        if state != self.state:
            self.state = state
            self.publish('run.state', state=state)
            self.engine.state_changed(self)

    @property
    def group(self) -> str:
        return (self.backend_info or {}).get('group', '')

    @property
    def busy(self) -> bool:
        return self.state in ACTIVE

    @property
    def chat(self) -> dict:
        return self.engine.store.get_chat(self.chat_id) or {}

    @property
    def brainstorming(self) -> bool:
        return self.chat.get('mode') == 'brainstorm'

    def info(self, text: str):
        self.info_text = text
        self.publish('run.info', text=text)

    def snapshot(self) -> dict:
        return {'chat': self.chat_id, 'state': self.state, 'partial': self.partial if self.busy else '',
                'info': self.info_text, 'model': self.model_text, 'error': self.error_text,
                'approvals': [self._card(a) for a in self.approvals[:1]],
                'tool_approvals': [self._tool_card(t) for t in self.tool_approvals],
                'route': dict(self.pending_route, kind='route') if self.pending_route else None,
                'budget': dict(self.pending_budget, kind='budget') if self.pending_budget else None,
                'cards': list(self.cards[-10:]), 'activity': list(self.turn.get('activity', []))[-10:],
                'backend': (self.backend_info or {}).get('key', '')}

    # ---- sending
    def send(self, text: str, requested: str, kind: str = '', meta: dict | None = None):
        chat = self.engine.store.get_chat(self.chat_id)
        if chat is None or self.busy or self.state == 'queued':
            return False
        extra = {'kind': kind} if kind else {}
        extra.update(meta or {})
        shown = (meta or {}).get('display', text)
        command = commands.parse(shown) if not kind else None        # 0.12: "/research …", "/claude …"
        force_size = ''
        if command and command['action'] in ('search', 'note', 'todo', 'page', 'unknown'):
            message = self.engine.store.add_message(self.chat_id, 'user', text, command=command['command'], **extra)
            self.publish('chat.message', message=message)
            self.engine.chats_changed()
            self.engine.run_command(self, command)
            return True
        if command and command['action'] == 'send':
            text_for_model = command['rest'] or text
            mention = mentions.parse('@' + command['target'] + ' ' + (command['rest'] or '.'), self.engine.backends)
            extra.update(prompt=text_for_model, command=command['command'])
        else:
            mention = mentions.parse(shown, self.engine.backends) if not kind else None
        if command and command['action'] == 'auto':
            requested = 'auto'
            force_size = {'fast': 'small', 'smart': 'large'}.get(command['tier'], '')
            extra.update(prompt=command['rest'] or text, command=command['command'])
        elif command and command['action'] == 'research':
            force_size = 'large'
            extra.update(prompt=commands.research_hint(self.engine.conf) + (command['rest'] or text),
                         command=command['command'], research=True)
        elif not command and not kind and self.engine.conf.get('research_auto', True) and \
                (self.engine.conf.get('zotero_enabled') or self.engine.conf.get('consensus_enabled')) and \
                commands.wants_research(shown):
            extra.update(prompt=commands.research_hint(self.engine.conf) + text, research=True)
        if mention:                                 # "@claude …": this message goes to the named backend
            requested = mention['key']
            extra['to'] = mention['key']
        if not kind:
            self.tool_rounds = 0
        message = self.engine.store.add_message(self.chat_id, 'user', text, **extra)
        self.publish('chat.message', message=message)
        self.engine.chats_changed()
        if self.brainstorming and not self._budget_ok(requested):
            return True
        self.engine.schedule(self, requested, explicit=bool(mention), force_size=force_size)
        return True

    def regenerate(self):
        if self.busy or self.state == 'queued':
            return
        if self.engine.store.drop_last_reply(self.chat_id):
            self.engine.chats_changed(self.chat_id)
            self.engine.schedule(self, self.chat.get('backend', 'auto'))

    def resume(self):
        """Resume after an interruption: the last user message is sent again."""
        if self.busy or self.state == 'queued':
            return False
        messages = self.chat.get('messages') or []
        if not messages:
            return False
        if messages[-1]['role'] != 'user':
            last_user = next((m for m in reversed(messages) if m['role'] == 'user'), None)
            if last_user is None:
                return False
            self.engine.store.add_message(self.chat_id, 'user', last_user['content'], kind='resume')
        self.set_state('idle')
        self.engine.schedule(self, self.chat.get('last_backend') or self.chat.get('backend', 'auto'))
        return True

    def _budget_ok(self, requested) -> bool:
        limit = int(self.chat.get('budget') or self.engine.conf.get('brainstorm_budget_tokens', 60000))
        used = self.engine.ledger.chat_tokens(self.chat_id, mode='brainstorm')
        if limit and used >= limit:
            self.pending_budget = {'id': card_id(), 'requested': requested, 'used': used, 'limit': limit}
            self.set_state('approval')
            self.publish('budget.asked', card=dict(self.pending_budget))
            return False
        return True

    def answer_budget(self, choice: str, card: str = ''):
        pending = self.pending_budget
        if not pending or (card and card != pending['id']):
            return False
        self.pending_budget = None
        self.publish('budget.answered', id=pending['id'], choice=choice)
        if choice == 'continue':
            self.engine.store.set_meta(self.chat_id, budget=int(pending['limit'] * 1.5) + 1)
            self.set_state('idle')
            self.engine.schedule(self, pending['requested'])
        else:
            self.set_state('idle')
            self.info('Brainstorming budget reached: nothing was sent.')
        return True

    def resume_after_route(self, choice: str, card: str = ''):
        decision = self.pending_route
        if not decision or (card and card != decision.get('id')):
            return False
        self.pending_route = None
        self.publish('route.answered', id=decision.get('id'), choice=choice)
        if choice == 'alternative' and decision.get('alternative'):
            self.begin(decision['alternative'], note=f"Running on {self.engine.label(decision['alternative'])}.")
        elif choice == 'anyway':
            self.begin(decision['backend'], note='Running in parallel on the same account.')
        else:
            self.engine.enqueue(self, decision['backend'])
        return True

    def workspace(self, project) -> Path:
        """The folder the agent works in: the chat's own git worktree when the project folder is in a git
        repository (created on first use), otherwise the project folder."""
        worktree = (self.chat.get('worktree') or {}).get('path')
        if worktree and Path(worktree).is_dir():
            return Path(worktree)
        folder = ctx.workspace_for(project, self.engine.root)
        if project and project.get('folder') and not self.brainstorming:
            try:
                info = self.engine.worktrees.ensure(self.chat_id, folder)
            except Exception as exc:                     # never blocks the chat: it then works in the folder
                info = {}
                self.info('No worktree (working in the project folder): ' + str(exc)[:200])
            if info.get('path'):
                return Path(info['path'])
        return folder

    def begin(self, key: str, note: str = '', tier: str = '', auto: bool = False):
        self.auto_routed = auto                     # 0.10: Auto chose: another agent may take over on a sign-in error
        info = scheduler.find(self.engine.backends, key)
        if info is None:
            self._fail(f'Model {key} is not available any more — choose another one in the message box.')
            return
        chat = self.engine.store.get_chat(self.chat_id)
        project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
        workspace = self.workspace(project)
        chat = self.engine.store.get_chat(self.chat_id)     # the worktree may just have been recorded
        conf = self.engine.conf
        brainstorming = chat.get('mode') == 'brainstorm'
        roots = policy.allowed_roots(conf, ctx.app_folders(), workspace)
        if workspace not in roots:
            roots = list(roots) + [workspace]
        library_folder = self.engine.library.folder((project or {}).get('id', '') or 'general')
        if library_folder not in roots:
            roots = list(roots) + [library_folder]
        skills_text = self.engine.skills_text(chat, info)
        library_text = '' if brainstorming else self.engine.library_text(project, bool(info['tools']))
        route_info = dict(info, route_note=note, route_tier=tier,         # 0.12: the agent can say how it was chosen
                          route_args=' '.join(engine_backends.tier_args(info['kind'], tier, conf)))
        try:
            context_file = ctx.build(chat, project, self.engine.store.projects(), conf, self.engine.root, workspace,
                                     roots, info['tools'] and not brainstorming, github_text=self.engine.github_text(),
                                     setup_text=self.engine.setup_text(route_info))
            extra = brainstorm.INSTRUCTIONS if brainstorming else self.engine.organizer_instructions()
            if not brainstorming and info['tools']:
                extra += self.engine.research_setup().get('text', '')     # 0.12: Zotero and Consensus
            if library_text:
                extra += '\n' + library_text
            if skills_text and not brainstorming:
                extra += '\n\n' + skills_text
            if extra:
                context_file.write_text(context_file.read_text(encoding='utf8') + '\n\n' + extra, encoding='utf8')
        except OSError:
            context_file = None
        messages = chat['messages']
        seen = int((chat.get('seen_by') or {}).get(key, 0))
        missed = messages[seen:-1] if messages and messages[-1]['role'] == 'user' else messages[seen:]
        text = (messages[-1].get('prompt') or messages[-1]['content']) if messages and messages[-1]['role'] == 'user' \
            else ''                                 # 0.12: a command's message reaches the model without the command
        if not text:
            return
        signature = (bool(conf.get('full_access')), tuple(str(r) for r in roots), str(workspace), bool(brainstorming))
        if (self.backend_info or {}).get('key') != key or self.backend is None or \
                (info['kind'] == 'pi' and not getattr(self.backend, 'running', False)) or \
                self._access_sig != signature:
            self._make_backend(info, workspace, roots, context_file, brainstorming)
        self._access_sig = signature
        self.backend_info = info
        if hasattr(self.backend, 'tier_args'):
            self.backend.tier_args = engine_backends.tier_args(info['kind'], tier, conf)
        if info['kind'] in ('claude-code', 'codex'):        # 0.12: research tools follow the settings each turn
            research = self.engine.research_setup()
            self.backend.research_args = research.get('codex_args', []) if info['kind'] == 'codex' else []
            self.backend.research_allowed = research.get('allowed', []) if info['kind'] == 'claude-code' else []
            if info['kind'] == 'claude-code' and getattr(self.backend, 'mcp_config', ''):
                self.engine.mcp_config(self.chat_id)
        chosen_tier = list(getattr(self.backend, 'tier_args', []) or [])
        self.partial = ''
        self.error_text = ''
        self.started_at = time.monotonic()
        self.turn = {'usage': {}, 'stats': {}, 'route': [], 'model': '', 'prompt': text,
                     'kind': messages[-1].get('kind', '')}
        if note:
            self.turn['route'].append(note)
        if chosen_tier:                             # 0.11: which strength Auto chose, shown under the reply
            what = chosen_tier[-1].replace('model_reasoning_effort=', '').strip('"')
            self.turn['route'].append(('quick' if tier == 'fast' else 'strongest') + ' · ' + what)
        self.tool_calls = 0
        self._talking = False
        self.set_state('running')
        self.engine.detail_state('thinking')
        self.model_text = info['label']
        self.publish('run.model', label=info['label'])
        if note:
            self.info(note)
        chat['last_backend'] = key
        self.engine.store.save_chat(chat)
        if info['kind'] in ('ollama', 'api', 'fake'):
            preamble = ctx.hub_text(project, self.engine.store.projects(), conf, roots, False,
                                   setup_text=self.engine.setup_text(route_info))
            if brainstorming:
                preamble += '\n\n' + brainstorm.INSTRUCTIONS
            else:
                preamble += self.engine.organizer_instructions()
                if library_text:
                    preamble += '\n' + library_text
                try:
                    host_extra = current_host().extra_instructions('direct') or ''
                except Exception:
                    host_extra = ''
                if host_extra:
                    preamble += '\n\n' + host_extra
                if skills_text:
                    preamble += '\n\n' + skills_text
            history = [{'role': 'user', 'content': '[Instructions for this conversation]\n' + preamble},
                       {'role': 'assistant', 'content': 'Understood.'}]
            history += [{'role': m['role'], 'content': (m.get('prompt') or m['content']) if m['role'] == 'user'
                         else m['content']} for m in messages if m['role'] in ('user', 'assistant')][-22:]
            self.backend.prompt_messages(history)
            return
        message = (ctx.recap(missed) if missed else '') + text
        if info['kind'] == 'pi':
            if getattr(self.backend, '_hub_ready', False) and self.backend.running:
                self.backend.prompt(message)
            else:
                self.pending_prompt = message
        elif getattr(self.backend, 'running', False):
            self.backend.prompt(message)
        else:
            self.pending_prompt = message

    def _make_backend(self, info: dict, workspace: Path, roots, context_file, brainstorming=False):
        self._drop_backend()
        conf = self.engine.conf
        full = bool(conf.get('full_access')) and not brainstorming
        sessions = self.engine.root / 'sessions'
        sessions.mkdir(parents=True, exist_ok=True)
        factory = self.engine.backend_factories.get(info['kind'])
        if factory is not None:
            backend = factory(self, info, workspace)
        elif info['kind'] == 'pi':
            if info.get('managed'):
                try:
                    current_host().judge_port_hook()
                except Exception:
                    pass
            backend = engine_backends.PiBackend(self.loop, info.get('executable', ''), workspace, sessions / 'pi',
                                                session_id='hub' + self.chat_id[1:25] + ('b' if brainstorming else ''),
                                                system_append=context_file, gate=GATE,
                                                env=dict(info.get('env') or {},
                                                         **self.engine.research_setup().get('env', {})))
            backend.approval.connect(self._pi_approval)
            backend.route.connect(self._route_event)
            backend._hub_ready = False

            def ready(b=backend):
                b._hub_ready = True
                if self.pending_prompt is not None:
                    message, self.pending_prompt = self.pending_prompt, None
                    self.loop.call_later(150, lambda m=message: b.prompt(m), owner=b)
            backend.ready.connect(ready)
        elif info['kind'] in ('claude-code', 'codex'):
            mcp_config = self.engine.mcp_config(self.chat_id) if info['kind'] == 'claude-code' else ''
            state = sessions / f"{info['kind']}-{self.chat_id}{'-brainstorm' if brainstorming else ''}.json"
            backend = engine_backends.CliBackend(self.loop, info['kind'], info['executable'], workspace, state,
                                                 roots=roots, full=full, mcp_config=mcp_config,
                                                 read_only=brainstorming, system_append=context_file)
        else:
            backend = engine_backends.DirectBackend(self.loop, info)
        backend.usage.connect(self._usage)
        backend.stats.connect(self._stats)
        backend.limits.connect(self.engine.record_limits)
        backend.text.connect(self._text)
        if hasattr(backend, 'retext'):
            backend.retext.connect(self._retext)
        backend.error.connect(self._error)
        backend.settled.connect(self._settled)
        backend.model.connect(self._model)
        backend.activity.connect(self._activity)
        backend.status.connect(lambda text: self.info(plain(text, 300)) if plain(text) else None)
        backend.stopped.connect(self._stopped)
        self.backend = backend
        backend.start()

    def _drop_backend(self):
        if self.backend is not None:
            try:
                self.backend.shutdown()
            except Exception:
                pass
            self.backend = None

    # ---- backend events
    def _text(self, part: str):
        if not self._talking and part.strip():
            self._talking = True
            self.engine.detail_state('talking')
        self.partial += part
        if len(self.partial) > 400_000:
            self.partial = self.partial[-400_000:]
        self.publish('run.delta', text=part)
        if time.monotonic() - self._saved_partial > 2:
            self._saved_partial = time.monotonic()
            self.engine.save_runs()

    def _retext(self, streamed: str, final: str):
        """A message ended: its streamed text is replaced by its final text (never appended twice)."""
        self.partial = merge_final(self.partial, streamed, final)
        self.publish('run.delta', text=self.partial, reset=True)

    def _model(self, m: str):
        label = (self.backend_info or {}).get('label', '')
        m = plain(m, 120)
        if m:
            self.turn['model'] = m
        self.model_text = f'{label} · {m}' if m else label
        self.publish('run.model', label=self.model_text)

    def _activity(self, text: str):
        text = plain(text, 300)
        if not text:
            return
        self._talking = False
        self.engine.detail_state('working')
        self.turn.setdefault('activity', []).append(text[:160])
        self.turn['activity'] = self.turn['activity'][-40:]
        self.publish('run.activity', text=text[:300])

    def _usage(self, u: dict):
        total = self.turn.setdefault('usage', {})
        for k in ('input_tokens', 'output_tokens', 'cached_tokens', 'cache_write_tokens'):
            if u.get(k) is not None:
                total[k] = int(total.get(k, 0)) + int(u[k] or 0)
        if u.get('cost_usd') is not None:
            total['cost_usd'] = round(float(total.get('cost_usd') or 0) + float(u['cost_usd']), 6)
        if u.get('source'):
            total['source'] = u['source']

    def _stats(self, s: dict):
        self.turn['stats'] = dict(s)
        self.engine.events.publish('local.stats', stats=dict(s, model=(self.backend_info or {}).get('model', '')))

    def _route_event(self, text: str):
        text = plain(text, 160)
        if not text:
            return
        route = self.turn.setdefault('route', [])
        if not route or route[-1] != text:
            route.append(text)
            if text.startswith('answered by '):
                self.turn['model'] = text[len('answered by '):]

    def _error(self, message: str):
        self.error_text = str(message)[:800]
        self.info('Error: ' + self.error_text)

    def _stopped(self):
        if self.busy:
            self._fail(self.error_text or 'The agent stopped.')

    def _fail(self, reason: str):
        self.error_text = reason
        message = self.engine.store.add_message(self.chat_id, 'note', 'Error: ' + reason)
        self.publish('chat.message', message=message)
        self.set_state('error')
        self.publish('run.finished')
        self.engine.released()

    def _meta(self) -> dict:
        info = self.backend_info or {}
        duration = round(time.monotonic() - self.started_at, 1) if self.started_at else None
        meta = {'model': info.get('label', ''), 'backend': info.get('key', ''), 'group': info.get('group', ''),
                'account': info.get('account') or scheduler.GROUP_LABELS.get(info.get('group', ''), ''),
                'actual_model': self.turn.get('model', ''), 'local': info.get('group') == 'local',
                'connection': info.get('kind', ''), 'duration_s': duration,
                'route': list(self.turn.get('route', []))[-6:], 'activity': list(self.turn.get('activity', []))[-20:],
                'mode': 'brainstorm' if self.brainstorming else 'normal'}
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
        if not text and self.error_text and getattr(self, 'auto_routed', False) and sign_in_error(self.error_text):
            # 0.10: Auto chose an agent that is not signed in: remember it and give the request to the next one
            key = (self.backend_info or {}).get('key', '')
            if self.engine.mark_unready(key, self.error_text):
                label = (self.backend_info or {}).get('label', key)
                self.info(f'{label} is not signed in; Auto skips it from now on.')
                self.error_text = ''
                self.auto_routed = False
                self.set_state('idle')
                self.engine.released()
                self.engine.schedule(self, 'auto')
                return
        chat = self.engine.store.get_chat(self.chat_id)
        key = (self.backend_info or {}).get('key', '')
        moves = ctx.find_moves(text)
        meta = self._meta()
        if text:
            kind = 'final_prompt' if self.turn.get('kind') == 'final_prompt_request' else ''
            message = self.engine.store.add_message(self.chat_id, 'assistant', ctx.strip_tags(text) or text, **meta,
                                                    **({'kind': kind} if kind else {}))
            self.publish('chat.message', message=message)
        elif self.error_text:
            message = self.engine.store.add_message(self.chat_id, 'note', 'Error: ' + self.error_text)
            self.publish('chat.message', message=message)
        try:
            self.engine.ledger.record(chat=self.chat_id, project=(chat or {}).get('project', ''), backend=key,
                                      group=usage_refresh.account_group(self.backend_info, meta['actual_model']),
                                      account=meta['account'],
                                      model=meta['actual_model'] or meta['model'], usage=meta.get('usage'),
                                      prompt_text=self.turn.get('prompt', ''), reply_text=text,
                                      duration_s=meta['duration_s'], mode=meta['mode'], stats=meta.get('stats'))
            self.engine.events.publish('usage.changed')
        except OSError:
            pass
        if chat is not None:
            chat = self.engine.store.get_chat(self.chat_id)
            chat.setdefault('seen_by', {})[key] = len(chat['messages'])
            if meta['mode'] == 'brainstorm':
                spec = brainstorm.latest_spec(chat['messages'])
                if spec:
                    chat['spec'] = spec
            self.engine.store.save_chat(chat)
        self.partial = ''
        for request in list(self.approvals):
            self._answer(request, False, silent=True)
        self.approvals.clear()
        self.set_state('error' if (self.error_text and not text) else 'done')
        self.publish('run.finished', ok=not (self.error_text and not text), title=(chat or {}).get('title', ''))
        self.engine.chats_changed()
        self.engine.released()
        self.engine.notify('run_finished', (chat or {}).get('title') or 'Agent Hub',
                           'Reply ready.' if text else ('Error: ' + self.error_text[:120]), chat=self.chat_id)
        if text and self.turn.get('kind') == 'final_prompt_request':
            self.publish('run.final_prompt', text=ctx.strip_tags(brainstorm.strip_spec(text)))
        if moves:
            self.engine.agent_move(self, moves[0])
        if text and not self.error_text:
            self._after_reply(text, key)

    # ---- calendar / to-do / e-mail tools and host follow-ups
    def _after_reply(self, text: str, key: str):
        from ..organizer import tools
        for source in (self.engine.skills.requests_in(text) if not self.brainstorming else [])[:3]:
            def fetch(src=source):
                return self.engine.skills.prepare(src, chat=self.chat_id)

            def failed(exc, src=source):
                message = self.engine.store.add_message(self.chat_id, 'note', f'Could not fetch {src}: {exc}',
                                                        kind='tool_note')
                self.publish('chat.message', message=message)
            self.info('Fetching for review: ' + source)
            self._workers.append(Worker(self.loop, fetch, None, failed))
        requests = tools.parse(text) if self.engine.organizer_enabled() else []
        if self.brainstorming:
            requests = [r for r in requests if r.get('tool') in tools.READ]
        if requests:
            if self.tool_rounds >= tools.MAX_ROUNDS:
                self.info('Tool limit for one question reached; ask again to continue.')
                return
            self.tool_rounds += 1
            self.info('Agent Hub tools: ' + ', '.join(str(r.get('tool')) for r in requests))
            organizer, conf = self.engine.organizer, dict(self.engine.conf)
            tool_ctx = self.engine.tool_context(self.chat_id)

            def work():
                return [dict(tools.dispatch(r, organizer, conf, approved=False, ctx=tool_ctx), request=r)
                        for r in requests]
            self._workers.append(Worker(self.loop, work, lambda results, k=key: self._tools_done(results, k)))
            return
        chat = self.chat

        def ask_host():                     # host hooks may touch its widgets: on the host's UI thread
            try:
                handled = current_host().handle_reply(text, chat, lambda message, summary='', k=key:
                                                      self.loop.call_soon(self._host_done, message, summary, k))
            except Exception:
                handled = False
            if handled:
                self.loop.call_soon(self.info, 'Working on the request in the application…')
        self.engine.in_ui(ask_host)

    def _tools_done(self, results: list, key: str):
        from ..organizer import tools
        summary = '; '.join(f"{r['tool']} {'ok' if r['ok'] else 'failed'}" for r in results)
        message = self.engine.store.add_message(self.chat_id, 'note', 'Agent Hub tools: ' + summary, kind='tool_note',
                                                details=[{'tool': r['tool'], 'ok': r['ok'], 'text': r['text'][:2000]}
                                                         for r in results])
        self.publish('chat.message', message=message)
        for r in results:
            if r.get('pending') == 'approval':
                request = {'id': card_id(), 'request': r['request'], 'title': r['title'], 'detail': r['detail']}
                self.tool_approvals.append(request)
                self.publish('tool.approval', card=self._tool_card(request))
                self.engine.notify('approval', 'Agent Hub: approval needed', r['title'], chat=self.chat_id)
            elif r.get('card'):
                card = dict(r['card'], text=r['text'], id=card_id())
                self.cards.append(card)
                self.publish('tool.card', card=card)
        self.engine.events.publish('organizer.changed')
        if tools.needs_followup(results) and not self.busy and self.state != 'queued':
            self.send(tools.result_message(results), key or self.chat.get('backend', 'auto'), kind='tool_result')

    @staticmethod
    def _tool_card(t: dict) -> dict:
        return {'id': t['id'], 'title': t['title'], 'detail': t['detail'], 'tool': t['request'].get('tool', '')}

    def answer_tool(self, card: str, allow: bool) -> bool:
        request = next((t for t in self.tool_approvals if t['id'] == card), None)
        if request is None:
            return False
        self.tool_approvals.remove(request)
        self.publish('tool.answered', id=card, allow=bool(allow))
        if not allow:
            message = self.engine.store.add_message(self.chat_id, 'note', 'Not changed (denied): ' + request['title'],
                                                    kind='tool_note')
            self.publish('chat.message', message=message)
            return True
        from ..organizer import tools
        organizer, conf = self.engine.organizer, dict(self.engine.conf)
        tool_ctx = self.engine.tool_context(self.chat_id)

        def done(results):
            r = results[0]
            message = self.engine.store.add_message(self.chat_id, 'note', ('Done: ' if r['ok'] else 'Failed: ') +
                                                    r['text'], kind='tool_note')
            self.publish('chat.message', message=message)
            self.engine.events.publish('organizer.changed')
        self._workers.append(Worker(self.loop, lambda: [tools.dispatch(request['request'], organizer, conf,
                                                                       approved=True, ctx=tool_ctx)], done))
        return True

    def _host_done(self, message, summary, key):
        if summary:
            self.info(summary)
        if message and not self.busy and self.state != 'queued':
            if self.tool_rounds >= 4:
                self.info('Action limit for one question reached; ask again to continue.')
                return
            self.tool_rounds += 1
            self.send(message, key or self.chat.get('backend', 'auto'), kind='host_result')

    def stop(self):
        if self.state == 'queued':
            self.engine.dequeue(self)
            self.set_state('idle')
            return
        if self.state == 'interrupted':
            self.set_state('idle')
            return
        if self.pending_route is not None or self.pending_budget is not None:
            self.pending_route = self.pending_budget = None
            self.set_state('idle')
            return
        if self.backend is not None and self.busy:
            for request in list(self.approvals):
                self._answer(request, False, silent=True)
            self.approvals.clear()
            self.backend.abort()
            if self.backend_info and self.backend_info['kind'] in ('claude-code', 'codex', 'ollama', 'api', 'fake'):
                return
            self.loop.call_later(4000, lambda: self._settled() if self.busy else None, owner=self)

    def shutdown(self):
        self._drop_backend()
        self.close()

    # ---- approvals
    def _pi_approval(self, request: dict):
        backend = self.backend
        rid = request.get('id')
        self.ask(request['tool'], request['input'], lambda decision, b=backend, i=rid:
                 b.answer(i, decision.get('behavior') == 'allow') if b is not None else None)

    def _card(self, request: dict) -> dict:
        return {'id': request['id'], 'title': request['title'], 'detail': request['detail'], 'tool': request['tool'],
                'outbound': request.get('outbound', ''), 'chat': self.chat_id,
                'rule': policy.rule_for(request['tool'], request['input']) if request['tool'] != 'pi-extension'
                and not request.get('outbound') else None,
                'waiting': len(self.approvals)}

    def ask(self, tool: str, tool_input: dict, reply):
        conf = self.engine.conf
        chat = self.chat
        if chat.get('mode') == 'brainstorm':                   # enforced here, whatever the model does
            verdict, reason = brainstorm.tool_decision(tool, conf, self.tool_calls)
            if verdict == 'allow':
                self.tool_calls += 1
                reply({'behavior': 'allow'})
            else:
                self.turn.setdefault('route', []).append('blocked: ' + policy.normalize(tool))
                reply({'behavior': 'deny', 'message': reason})
            return
        project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
        workspace = self.workspace(project)
        roots = policy.allowed_roots(conf, ctx.app_folders(), workspace)
        if workspace not in roots:
            roots = list(roots) + [workspace]
        if tool == 'pi-extension':
            verdict = 'allow' if conf.get('full_access') else 'ask'
            title, detail = tool_input.get('title') or 'Pi extension', tool_input.get('message', '')
        else:
            verdict = policy.decide(tool, tool_input, conf, roots, cwd=workspace)
            title, detail = policy.describe(tool, tool_input)
        if verdict == 'allow':
            reply({'behavior': 'allow'})
            return
        outbound = policy.outbound(tool, tool_input) if tool != 'pi-extension' else ''
        request = {'id': card_id(), 'tool': tool, 'input': tool_input, 'reply': reply, 'title': title,
                   'detail': detail, 'outbound': outbound}
        self.approvals.append(request)
        self.set_state('approval')
        if len(self.approvals) == 1:
            self.publish('approval.asked', card=self._card(request))
        self.engine.notify('approval', 'Agent Hub: approval needed', title, chat=self.chat_id)

    def answer_approval(self, choice: str, card: str = '', device: str = '') -> bool:
        """'allow' · 'always' · 'deny' for the oldest waiting request (``card`` must match it when given)."""
        if not self.approvals or choice not in ('allow', 'always', 'deny'):
            return False
        if card and self.approvals[0]['id'] != card:
            return False
        request = self.approvals.pop(0)
        if choice == 'always' and request['tool'] != 'pi-extension' and not request.get('outbound'):
            rule = policy.rule_for(request['tool'], request['input'])
            if rule:
                self.engine.add_rule(rule)
        if choice == 'always' and request.get('outbound'):
            choice = 'allow'                    # outbound actions are never stored as "Always allow"
        self._answer(request, choice in ('allow', 'always'))
        self.publish('approval.answered', id=request['id'], choice=choice, device=device)
        if self.approvals:
            self.publish('approval.asked', card=self._card(self.approvals[0]))
        elif self.state == 'approval':
            self.set_state('running')
        return True

    def _answer(self, request, ok: bool, silent=False):
        try:
            request['reply']({'behavior': 'allow'} if ok else
                             {'behavior': 'deny', 'message': 'The user denied this action.' if not silent else
                              'The turn ended before the user answered.'})
        except Exception:
            pass
        if silent:
            self.publish('approval.answered', id=request['id'], choice='expired', device='')


# ====================================================================== the engine
class Engine:
    def __init__(self, root: Path | None = None, loop=None, detect=True):
        host = current_host()
        self.loop = loop or shared()
        self.root = Path(root) if root else Path(host.data_dir())
        self.root.mkdir(parents=True, exist_ok=True)
        self.events = EventLog()
        self.backend_factories = {}
        self.notifiers = []
        self.ui = None                      # callable(fn) running fn on the host's UI thread (Qt shell)
        self.backends: list[dict] = []
        self.ai_conf = {}
        self.runs: dict[str, Run] = {}
        self.queue: list[tuple[Run, str]] = []
        self.github = {'installed': False, 'login': '', 'error': ''}
        self._organizer = None
        self._overall = 'idle'
        self._detect = detect

        def init():
            from ..migrate import migrate_legacy
            self.migration = migrate_legacy(self.root, host.legacy_data_dirs())
            self.store = Store(self.root, defaults=host.default_projects())
            if self.migration.get('copied'):
                self.store.restore_default_projects()
            self.ledger = Ledger(self.root)
            self.limits = Limits(self.root)
            self.conf = hubsettings.load(self.root)
            self.approval_server = ApprovalServer(self.loop, self._mcp_request)
            from . import skills as skills_mod, worktrees as worktrees_mod
            self.skills = skills_mod.Library(self)
            self.worktrees = worktrees_mod.Worktrees(self)
            from ..library import Library as ProjectLibrary
            from ..files import FileStore
            from ..organizer.watches import WatchStore
            self.library = ProjectLibrary(self.root)
            self.files = FileStore(self.root)
            self.watches = WatchStore(self.root)
            self._restore_runs()
            if detect:
                self.refresh_backends()
                self.auto_refresh_usage()
        self.loop.run_sync(init)

    def call(self, fn, *args, timeout: float = 30.0):
        return self.loop.run_sync(fn, *args, timeout=timeout)

    # ---- notifications (web push, desktop): listeners get (kind, title, text, data)
    def notify(self, kind: str, title: str, text: str, **data):
        self.events.publish('notify', kind=kind, title=title, text=text, data=data)
        for fn in list(self.notifiers):
            try:
                fn(kind, title, text, data)
            except Exception:
                pass

    # ---- organizer
    @property
    def organizer(self):
        if self._organizer is None:
            from .. import organizer
            self._organizer = organizer.shared()
        return self._organizer

    def organizer_enabled(self) -> bool:
        return bool(self.conf.get('assistant_organizer', True))

    def organizer_instructions(self) -> str:
        if not self.organizer_enabled():
            return ''
        try:
            from ..organizer import tools
            return '\n' + tools.instructions(self.organizer, bool(self.conf.get('assistant_mail', True)))
        except Exception:
            return ''

    def library_text(self, project: dict | None, tools: bool) -> str:
        try:
            return self.library.context_text((project or {}).get('id', '') or 'general', tools)
        except Exception:
            return ''

    def tool_context(self, chat_id: str) -> dict:
        """What the project-aware assistant tools need (see organizer.project_tools)."""
        chat = self.store.get_chat(chat_id) or {}
        project = self.store.project(chat.get('project', '')) if chat.get('project') else None
        roots = [r for r in self.conf.get('file_search_roots') or [] if r]
        return {'library': self.library, 'project': project, 'chat': chat_id, 'watches': self.watches,
                'search_roots': roots or None}

    def skills_text(self, chat: dict, info: dict) -> str:
        try:
            return (self.skills.instructions() + '\n\n' + self.skills.context_for(chat, info)).strip()
        except Exception:
            return ''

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
                self.events.publish('limits.changed')
        except (OSError, TypeError, ValueError):
            pass

    # ---- settings
    def save_settings(self, conf: dict):
        self.conf = hubsettings.save(self.root, conf)
        self.events.publish('settings.changed')
        return self.conf

    def add_rule(self, rule: dict):
        conf = dict(self.conf)
        conf['always_rules'] = [r for r in conf.get('always_rules', []) if r != rule] + [rule]
        self.save_settings(conf)

    # ---- backends
    def refresh_backends(self):
        try:
            self.ai_conf = current_host().ai_config() or {}
        except Exception:
            self.ai_conf = {}
        self.backends = scheduler.detect_backends(self.ai_conf) if self._detect else list(self.backends)
        self.events.publish('backends.changed')
        if self._detect:
            self._warm_accounts()

    def _warm_accounts(self):
        """Sign-in states (for the setup context and the rings of Pi's accounts), read in the background."""
        import os
        import threading
        from .. import setup_info
        if os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
            return
        backends, conf = list(self.backends), dict(self.ai_conf)

        def work():
            try:
                setup_info.accounts(backends, conf, refresh=True)
                self.loop.call_soon(lambda: self.events.publish('backends.changed'))
            except Exception:
                pass
        threading.Thread(target=work, name='accounts', daemon=True).start()

    def auto_refresh_usage(self) -> list[str]:
        """Rings older than 3 hours are refreshed in the background when Settings › Routing & usage allows it."""
        try:
            return usage_refresh.auto_refresh(self.conf, self.limits, list(self.backends), on_done=lambda:
                                              self.loop.call_soon(lambda: self.events.publish('limits.changed')))
        except Exception:
            return []

    def run_command(self, run: 'Run', command: dict):
        """0.12: commands Mona answers itself, without a model: /zotero, /consensus, /note, /todo."""
        def reply(text: str, role: str = 'note'):
            message = self.store.add_message(run.chat_id, role, text, command=command['command'])
            run.publish('chat.message', message=message)
            self.chats_changed(run.chat_id)

        action, rest = command['action'], command['rest']
        if action == 'unknown':
            reply(f"/{command['command']} is not a command. Type / to see them, or open Settings › Commands.")
            return
        if action == 'page':
            reply(f"/{command['command']} works in the message box of the chat page.")
            return
        if not rest:
            reply(f"/{command['command']} needs some text after it.")
            return
        if action in ('note', 'todo'):
            try:
                if action == 'note':
                    note = self.organizer.notes.create({'body': rest, 'chat': run.chat_id})
                    reply(f"Saved as a note: “{note.get('title', '')}”.")
                else:
                    task = self.organizer.todo.create({'title': rest}, created_by='user')
                    reply(f"Added to your to-do list: “{task.get('title', rest)}”.")
                self.events.publish('organizer.changed', kind='notes' if action == 'note' else 'todo')
            except Exception as exc:
                reply(f'Could not save it: {exc}')
            return
        conf = dict(self.conf)

        def search():                                # network: never on the engine loop
            from ..research import library, tools
            try:
                if command['source'] == 'zotero':
                    text = commands.format_zotero(library.zotero_search(rest, 10, conf=conf))
                else:
                    text = '**Consensus**\n\n' + tools.consensus_search(rest, conf)
                role = 'assistant'
            except library.LiteratureError as exc:
                text, role = str(exc), 'note'
            except Exception as exc:
                text, role = f'The search failed: {exc}', 'note'
            self.loop.call_soon(lambda: reply(text, role))
        threading.Thread(target=search, daemon=True, name='mona-research-search').start()

    def research_setup(self) -> dict:
        """0.12: the research tools for this turn ({} when neither Zotero nor Consensus is on): the MCP entry for
        Claude Code, the -c options for Codex and the tool name Claude Code may use without asking."""
        conf = self.conf
        if not (conf.get('zotero_enabled') or conf.get('consensus_enabled')):
            return {}
        from ..research import tools as research
        from ..agents.security import CredentialStore
        vault = getattr(CredentialStore.vault, 'folder', None)
        return {'name': research.ZOTERO_SERVER, 'mcp': research.mcp_entry(self.root, vault),
                'codex_args': research.codex_args(self.root, vault), 'allowed': ['mcp__' + research.ZOTERO_SERVER],
                'env': research.helper_env(self.root, vault), 'text': research.agent_context(conf)}

    def restart_pi_backends(self):
        """0.12: Pi reads its router setup when it starts: idle Pi processes stop, the next message starts Pi again."""
        for run in self.runs.values():
            if (run.backend_info or {}).get('kind') == 'pi' and not run.busy:
                try:
                    run._drop_backend()
                except Exception:
                    pass
        return True

    def refresh_github(self):
        from .. import github
        self.github = github.status()
        return self.github

    def setup_text(self, info: dict | None = None) -> str:
        """What the assistant knows about this setup (accounts, backend, routing, permissions, skills)."""
        try:
            from .. import setup_info
            return setup_info.context_text(self.backends, self.conf, info, setup_info.skill_names(self.root))
        except Exception:
            return ''

    def github_text(self) -> str:
        from .. import github
        return github.agent_context(self.github.get('login', ''))

    def label(self, key: str) -> str:
        if key == 'auto':
            return 'Auto'
        b = scheduler.find(self.backends, key)
        return b['label'] if b else key

    def mcp_config(self, chat_id: str) -> str:
        folder = self.root / 'context'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'mcp-{chat_id}.json'
        servers = {'spmhub': {
            'type': 'stdio', 'command': sys.executable,
            'args': [str(MCP), '--port', str(self.approval_server.port), '--token', self.approval_server.token,
                     '--chat', chat_id]}}
        research = self.research_setup()
        if research:                                 # 0.12: Zotero and Consensus for Claude Code
            servers[research['name']] = research['mcp']
        path.write_text(json.dumps({'mcpServers': servers}), encoding='utf8')
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return str(path)

    # ---- runs
    def run_for(self, chat_id: str) -> Run:
        run = self.runs.get(chat_id)
        if run is None:
            run = Run(self, chat_id)
            self.runs[chat_id] = run
        return run

    def mark_unready(self, key: str, why: str) -> bool:
        """An agent failed for lack of a sign-in: Auto skips it until the backends are detected again (after a
        sign-in, Settings, or a restart). False when it was already known, or no other agent could answer."""
        b = scheduler.find(self.backends, key)
        if b is None or not b.get('ready', True):
            return False
        if not any(o.get('ready', True) and o['key'] != key for o in self.backends):
            return False
        b['ready'] = False
        b['ready_note'] = str(why)[:200]
        self.events.publish('backends.changed')
        return True

    def running_counts(self) -> dict:
        counts = {}
        for run in self.runs.values():
            working = run.state == 'running' or (run.state == 'approval' and run.approvals)
            if working and run.group:
                counts[run.group] = counts.get(run.group, 0) + 1
        return counts

    def busy_names(self) -> dict:
        names = {}
        for run in self.runs.values():
            if run.busy and run.group:
                names.setdefault(run.group, (self.store.get_chat(run.chat_id) or {}).get('title', ''))
        return names

    def schedule(self, run: Run, requested: str, explicit: bool = False, force_size: str = ''):
        chat = self.store.get_chat(run.chat_id) or {}
        last = (chat.get('messages') or [{}])[-1]
        text = last.get('prompt') or last.get('content', '')
        if chat.get('mode') == 'brainstorm' and requested == 'auto':
            requested = brainstorm.choose_backend(self.backends, self.conf, self.running_counts()) or 'auto'
            size, need_tools = 'small', False
        else:
            size, _why = scheduler.task_size(text, self.ai_conf)
            if force_size in ('small', 'large'):        # 0.12: /quick, /deep, /research
                size = force_size
            need_tools = requested == 'auto' and size == 'large'
        decision = scheduler.plan(requested, self.backends, self.running_counts(), self.conf, size=size,
                                  need_tools=need_tools, busy_names=self.busy_names(), explicit=explicit)
        if explicit and not decision['backend']:
            run._fail(decision['reason'] + ' Pick another model, or install and sign in to it in Settings › Agents.')
            return
        if decision['action'] == 'run':
            note = decision['reason'] if (requested == 'auto' or decision.get('alternative')) else ''
            if explicit:
                note = 'Sent to ' + self.label(decision['backend']) + ', as you asked.'
            if chat.get('mode') == 'brainstorm':
                note = 'Brainstorming (no execution) · ' + self.label(decision['backend'])
            run.begin(decision['backend'], note=note, tier=decision.get('tier', '') if requested == 'auto' else '',
                      auto=requested == 'auto' and not explicit)
        elif decision['action'] == 'ask':
            run.pending_route = dict(decision, id=card_id(), label=self.label(decision['backend']),
                                     alt_label=self.label(decision.get('alternative') or ''))
            run.set_state('approval')
            run.publish('route.asked', card=dict(run.pending_route))
        else:
            run.info(decision['reason'])
            self.enqueue(run, decision['backend'])
        self.save_runs()

    def enqueue(self, run: Run, key: str):
        if not key:
            run._fail('No model is set up yet: open Settings › AI Providers & Accounts first.')
            return
        self.queue = [(r, k) for r, k in self.queue if r is not run] + [(run, key)]
        run.queued_key = key
        run.set_state('queued')

    def dequeue(self, run: Run):
        self.queue = [(r, k) for r, k in self.queue if r is not run]

    def released(self):
        self.loop.call_soon(self._start_queued)
        self.save_runs()

    def _start_queued(self):
        for run, key in list(self.queue):
            info = scheduler.find(self.backends, key)
            if info is None:
                continue
            if scheduler.capacity(info, self.running_counts(), self.conf) > 0:
                self.dequeue(run)
                run.begin(key, note='Started from the queue.')

    def state_changed(self, run: Run):
        self.save_runs()
        states = [r.state for r in self.runs.values()]
        state = ('listening' if 'approval' in states else 'working' if 'running' in states else
                 'error' if 'error' in states else 'success' if 'done' in states else 'idle')
        if state != self._overall:
            self._overall = state
            self.detail_state(state)

    def detail_state(self, state: str):
        self.events.publish('overall', state=state)

        def tell_host():
            try:
                current_host().assistant_state(state)
            except Exception:
                pass
        self.in_ui(tell_host)

    def in_ui(self, fn):
        """Run a host hook on the host's UI thread when a UI dispatcher is installed (the Qt shell does it),
        otherwise here (headless server: hosts have no widgets)."""
        if self.ui is not None:
            self.ui(fn)
        else:
            fn()

    def chats_changed(self, chat_id: str = ''):
        self.events.publish('chats.changed', chat=chat_id)

    # ---- persistence of the run table (restart → interrupted + Resume)
    def _runs_file(self) -> Path:
        return self.root / 'engine' / 'runs.json'

    def save_runs(self):
        data = {'saved': time.time(), 'runs': {}, 'queue': [[r.chat_id, k] for r, k in self.queue]}
        for chat_id, run in self.runs.items():
            if run.busy or run.state in ('queued', 'interrupted'):
                data['runs'][chat_id] = {'state': run.state, 'backend': (run.backend_info or {}).get('key', ''),
                                         'partial': run.partial[-20000:], 'queued': getattr(run, 'queued_key', '')}
        try:
            atomic_json(self._runs_file(), data)
        except OSError:
            pass

    def _restore_runs(self):
        try:
            data = json.loads(self._runs_file().read_text(encoding='utf8'))
        except (OSError, ValueError):
            return
        for chat_id, saved in (data.get('runs') or {}).items():
            if self.store.get_chat(chat_id) is None:
                continue
            run = self.run_for(chat_id)
            if saved.get('state') in ('running', 'approval', 'queued', 'interrupted'):
                if saved.get('partial') and saved.get('state') != 'interrupted':
                    self.store.add_message(chat_id, 'note', 'Interrupted reply (partial):\n' + saved['partial'],
                                           kind='interrupted')
                run.state = 'interrupted'
                run.info_text = 'Interrupted when the engine stopped — Resume sends the last message again.'
        self.save_runs()

    def interrupted(self) -> list[str]:
        return [c for c, r in self.runs.items() if r.state == 'interrupted']

    # ---- brainstorming → execution
    def generate_final_prompt(self, chat_id: str):
        run = self.run_for(chat_id)
        run.send(brainstorm.final_prompt_request(), (self.store.get_chat(chat_id) or {}).get('backend', 'auto'),
                 kind='final_prompt_request')
        return run

    def start_execution(self, brainstorm_id: str, prompt: str, backend: str = 'auto') -> dict:
        source = self.store.get_chat(brainstorm_id) or {}
        chat = self.store.new_chat(project=source.get('project', ''), backend=backend,
                                   title='Execution: ' + (source.get('title') or 'brainstorming')[:100])
        self.store.set_meta(chat['id'], links={'brainstorm': brainstorm_id})
        links = dict(source.get('links') or {})
        links['executions'] = list(links.get('executions', [])) + [chat['id']]
        if source:
            self.store.set_meta(brainstorm_id, links=links)
        self.chats_changed()
        self.run_for(chat['id']).send(prompt, backend, kind='execution_prompt')
        return self.store.get_chat(chat['id'])

    # ---- approvals from Claude Code (MCP)
    def _mcp_request(self, chat_id: str, tool: str, tool_input: dict, reply):
        run = self.runs.get(chat_id)
        if run is None:
            reply({'behavior': 'deny', 'message': 'This chat is no longer open in Agent Hub.'})
            return
        run.ask(tool, tool_input, reply)

    # ---- sorting
    def agent_move(self, run: Run, project_name: str):
        project = self.store.project_by_name(project_name)
        chat = self.store.get_chat(run.chat_id)
        if project is None or chat is None or chat.get('project') == project['id']:
            return
        self.propose_move(run.chat_id, {'project': project['id'], 'name': project['name'], 'by': 'agent'})

    def propose_move(self, chat_id: str, suggestion: dict):
        verdict = policy.decide('hub_move', {'project_name': suggestion['name']}, self.conf, [])
        if verdict == 'allow':
            self.store.move_chat(chat_id, suggestion['project'])
            self.chats_changed(chat_id)
            run = self.runs.get(chat_id)
            if run is not None:
                run.info(f"Moved to the project “{suggestion['name']}”.")
            return
        chat = self.store.get_chat(chat_id)
        if chat is not None:
            chat['sort_asked'] = True
            self.store.save_chat(chat)
        self.events.publish('move.suggested', chat=chat_id, suggestion=dict(suggestion, id=card_id()))

    def snapshot(self) -> dict:
        return {'epoch': self.events.epoch, 'seq': self.events.seq, 'overall': self._overall,
                'runs': {c: r.snapshot() for c, r in self.runs.items()},
                'queue': [r.chat_id for r, _ in self.queue]}

    def shutdown(self):
        def stop():
            self.save_runs()
            for run in list(self.runs.values()):
                try:
                    run.shutdown()
                except Exception:
                    pass
            self.approval_server.close()
        try:
            self.loop.run_sync(stop, timeout=10)
        except TimeoutError:
            pass


def free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port
