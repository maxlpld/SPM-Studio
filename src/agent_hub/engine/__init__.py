"""Agent Hub engine without Qt: chats, runs, approvals, organizer, skills, worktrees, devices and the HTTP API.

Everything here runs in plain Python threads around one *engine loop* (``loop.Loop``): every change of engine
state happens on that thread, exactly like the Qt event loop of the native interface, so the ported run logic
keeps the same ordering guarantees. Clients (the Qt shell, SPM Studio, browsers, the iPhone web app) talk to it
through ``/api/v1`` and one WebSocket event stream (``server.py``).
"""
API_VERSION = 1
