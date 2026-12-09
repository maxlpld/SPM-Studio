"""Research tools for every agent: an MCP server over stdio, a command line, and the agents' instructions (0.12).

The same read-only tools in three ways:

* **MCP** (``python -m agent_hub.research --mcp``): Claude Code and Codex get it with each turn, as the
  ``mona-research`` server: ``zotero_search``, ``zotero_item``, ``zotero_collections``, ``zotero_fulltext`` and,
  when signed in, ``consensus_search``;
* **command line** for agents with a shell (Pi)::

      python -m agent_hub.research search "coral reef bleaching" --limit 10
      python -m agent_hub.research item ABCD2345
      python -m agent_hub.research consensus "does sleep improve memory?"
      python -m agent_hub.research status

* the chat commands ``/zotero`` and ``/consensus`` (Mona runs the search itself and shows the result).
"""
from __future__ import annotations

import json
import os
import sys

from .library import (LiteratureError, MAX_RESULTS, ZOTERO_SERVER, CONSENSUS_MCP_URL, settings, zotero_enabled,
                      consensus_enabled, zotero_search, zotero_item, zotero_collections, zotero_fulltext,
                      zotero_status)


def helper_command(python: str | None = None) -> list[str]:
    return [python or sys.executable, '-m', 'agent_hub.research']


def helper_env(root, vault_folder=None) -> dict:
    """What the helper process needs to read Mona's settings and secrets."""
    env = {'MONA_RESEARCH_ROOT': str(root)}
    if vault_folder:
        env['MONA_RESEARCH_VAULT'] = str(vault_folder)
    return env


def mcp_entry(root, vault_folder=None, python: str | None = None) -> dict:
    command = helper_command(python)
    return {'type': 'stdio', 'command': command[0], 'args': command[1:] + ['--mcp'],
            'env': helper_env(root, vault_folder)}


def codex_args(root, vault_folder=None, python: str | None = None) -> list[str]:
    """``-c`` options that give one Codex run the research server (nothing is written to Codex' own config)."""
    command = helper_command(python)
    env = helper_env(root, vault_folder)
    args = ['-c', f'mcp_servers.{ZOTERO_SERVER}.command={json.dumps(command[0])}',
            '-c', f'mcp_servers.{ZOTERO_SERVER}.args={json.dumps(command[1:] + ["--mcp"])}']
    for key, value in env.items():
        args += ['-c', f'mcp_servers.{ZOTERO_SERVER}.env.{key}={json.dumps(value)}']
    return args


def agent_context(conf: dict, python: str | None = None) -> str:
    """Paragraphs for the agents' instructions (empty when no source is on)."""
    consensus, zotero = consensus_enabled(conf), zotero_enabled(conf)
    if not consensus and not zotero:
        return ''
    command = ' '.join(f'"{part}"' if ' ' in part else part for part in helper_command(python))
    lines = ['', '## Research sources the user connected',
             'Use them whenever the user asks for literature, references, prior work, a value from a paper or what '
             'is in their library. Look in their Zotero library first, then search Consensus. Cite what you use '
             '(authors, year, title, DOI or link) and never invent a reference: if a search finds nothing, say so.',
             f'With MCP tools, use the `{ZOTERO_SERVER}` server. With a shell, the same as JSON on stdout:']
    if zotero:
        lines += [f'- Zotero (read-only): `{command} search "<words>" --limit 10`, `{command} item <KEY>`, '
                  f'`{command} collections`, `{command} fulltext <KEY>`.']
    if consensus:
        lines += [f'- Consensus (peer-reviewed papers, the user\'s own account): `{command} consensus "<question>"`. '
                  'If it says the sign-in is missing or expired, tell the user to open Settings › Research sources. '
                  'Never ask for a password.']
    return '\n'.join(lines) + '\n'


# ------------------------------------------------------------------------ MCP stdio
TOOLS = [
    {'name': 'zotero_search',
     'description': 'Search the user\'s Zotero library (title, authors, year, tags, indexed full text). '
                    'Returns compact records with their item key.',
     'inputSchema': {'type': 'object', 'required': ['query'], 'properties': {
         'query': {'type': 'string', 'description': 'Words to look for'},
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': MAX_RESULTS, 'default': 10},
         'collection': {'type': 'string', 'description': 'Optional collection key to search in'}}}},
    {'name': 'zotero_item',
     'description': 'One Zotero item by key: abstract, DOI, notes and attachment names.',
     'inputSchema': {'type': 'object', 'required': ['key'], 'properties': {'key': {'type': 'string'}}}},
    {'name': 'zotero_collections',
     'description': 'List the collections (folders) of the Zotero library.',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'zotero_fulltext',
     'description': 'Indexed full text of a Zotero item or PDF attachment, when Zotero has indexed it.',
     'inputSchema': {'type': 'object', 'required': ['key'], 'properties': {
         'key': {'type': 'string'}, 'max_chars': {'type': 'integer', 'default': 40000}}}},
]


CONSENSUS_TOOL = {
    'name': 'consensus_search',
    'description': 'Search peer-reviewed papers with Consensus (consensus.app), using the user\'s own account. '
                   'Returns papers with takeaways and links.',
    'inputSchema': {'type': 'object', 'required': ['query'], 'properties': {
        'query': {'type': 'string', 'description': 'A question or topic in plain words'}}}}


def available_tools(conf: dict | None = None) -> list[dict]:
    """Zotero tools, plus Consensus when the user enabled it and is signed in."""
    try:
        conf = conf or settings()
    except Exception:
        conf = {}
    tools = list(TOOLS) if zotero_enabled(conf) else []
    try:
        from . import consensus
        if consensus_enabled(conf) and consensus.signed_in():
            tools.append(CONSENSUS_TOOL)
    except Exception:
        pass
    return tools


def consensus_search(query: str, conf: dict | None = None) -> str:
    conf = conf or settings()
    if not consensus_enabled(conf):
        raise LiteratureError('Consensus is not connected. The user can connect it in Settings › Research sources.')
    from . import consensus
    try:
        return consensus.search(query)
    except consensus.ConsensusError as exc:
        raise LiteratureError(str(exc)) from exc


def call_tool(name: str, arguments: dict):
    arguments = arguments or {}
    if name == 'consensus_search':
        return consensus_search(str(arguments.get('query', '')))
    if name == 'zotero_search':
        return zotero_search(str(arguments.get('query', '')), arguments.get('limit', 10),
                             str(arguments.get('collection', '') or ''))
    if name == 'zotero_item':
        return zotero_item(str(arguments.get('key', '')))
    if name == 'zotero_collections':
        return zotero_collections()
    if name == 'zotero_fulltext':
        return zotero_fulltext(str(arguments.get('key', '')), arguments.get('max_chars', 40000))
    raise LiteratureError('Unknown tool ' + str(name))


def handle_mcp(message: dict):
    """Answer one JSON-RPC message; ``None`` for notifications."""
    method = message.get('method')
    msg_id = message.get('id')
    if msg_id is None:
        return None
    def reply(result):
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}
    if method == 'initialize':
        requested = (message.get('params') or {}).get('protocolVersion') or '2024-11-05'
        return reply({'protocolVersion': requested, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': ZOTERO_SERVER, 'version': '1.0'},
                      'instructions': 'Read-only access to the user\'s Zotero library and Consensus search.'})
    if method == 'ping':
        return reply({})
    if method == 'tools/list':
        return reply({'tools': available_tools()})
    if method == 'tools/call':
        params = message.get('params') or {}
        try:
            result = call_tool(params.get('name'), params.get('arguments') or {})
            text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1)
            return reply({'content': [{'type': 'text', 'text': text}], 'isError': False})
        except LiteratureError as exc:
            return reply({'content': [{'type': 'text', 'text': str(exc)}], 'isError': True})
        except Exception as exc:                     # never crash the server on one bad call
            return reply({'content': [{'type': 'text', 'text': f'Internal error: {exc}'}], 'isError': True})
    if method in ('resources/list', 'prompts/list'):
        return reply({method.split('/')[0]: []})
    return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32601, 'message': 'Method not found: ' + str(method)}}


def serve_mcp(stdin=None, stdout=None) -> int:
    """Newline-delimited JSON-RPC over stdio (the MCP stdio transport)."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            answer = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            answer = handle_mcp(message) if isinstance(message, dict) else None
        if answer is not None:
            stdout.write(json.dumps(answer, ensure_ascii=False) + '\n')
            stdout.flush()
    return 0


# ------------------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--mcp' in argv:
        return serve_mcp()
    parser = argparse.ArgumentParser(prog='python -m agent_hub.research',
                                     description='Read-only access to the literature sources connected in '
                                                 'Mona (Zotero library, Consensus search).')
    sub = parser.add_subparsers(dest='command', required=True)
    s = sub.add_parser('search', help='search the library')
    s.add_argument('query')
    s.add_argument('--limit', type=int, default=10)
    s.add_argument('--collection', default='')
    i = sub.add_parser('item', help='one item with abstract and notes')
    i.add_argument('key')
    sub.add_parser('collections', help='list collections')
    f = sub.add_parser('fulltext', help='indexed text of an item or attachment')
    f.add_argument('key')
    f.add_argument('--max-chars', type=int, default=40000)
    c = sub.add_parser('consensus', help='search peer-reviewed papers with Consensus')
    c.add_argument('query')
    sub.add_parser('status', help='check the sources')
    args = parser.parse_args(argv)
    try:
        if args.command == 'search':
            result = zotero_search(args.query, args.limit, args.collection)
        elif args.command == 'item':
            result = zotero_item(args.key)
        elif args.command == 'collections':
            result = zotero_collections()
        elif args.command == 'fulltext':
            result = zotero_fulltext(args.key, args.max_chars)
        elif args.command == 'consensus':
            result = consensus_search(args.query)
        else:
            result = zotero_status()
    except LiteratureError as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stdout)
        return 1
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
