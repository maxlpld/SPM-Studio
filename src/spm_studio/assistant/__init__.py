"""The AI panel of SPM Studio: connect your own AI and talk to it next to your scans.

Nothing here runs or is imported until the panel is opened. An AI is connected in one of three ways — signed in
with the browser (the provider's own command-line agent, used with your subscription), a cloud AI with an API
key, or a local AI with an API on this computer — and several can be connected at once: each chat says which one
and which model answers, chosen by hand in the message box. Chats, projects and the usage of each account are kept
on this computer only.

* ``accounts`` / ``models`` — what is connected and the models each account offers now (asked from the provider).
* ``core`` — chats that run side by side, permissions, usage (Qt, no widgets).
* ``projects`` / ``context`` — the built-in *Scripts* and *Personalisation* projects and what the AI is told.
* ``ui`` — the docked panel.
"""
