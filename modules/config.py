"""Shared constants and settings accessor for the ACP plugin."""

from __future__ import annotations

import sublime

_SETTINGS_FILE = 'ACP.sublime-settings'

def settings():
    """Return the (cached) ``Settings`` object for ``ACP.sublime-settings``."""
    return sublime.load_settings(_SETTINGS_FILE)


DEFAULT_TIMEOUT = 600              # agent command timeout (s)
CACHE_TTL_DEFAULT = 300            # file-walker cache expiry (s)
TOOL_CALLS_DEFAULT = 'enabled'     # render terminal tool calls as single-line bullets
IDLE_TIMEOUT_DEFAULT = 900         # daemon idle shutdown timeout (s)
PERMISSION_PROMPT_TIMEOUT = 300    # hard cap on interactive permission waits (s)
IDLE_TIMER_INTERVAL = 30           # idle-timeout check interval (s)
INPUT_VIEW_NAME = 'acp_input'      # prompt input panel view name
SPINNER_INTERVAL_MS = 250          # spinner frame interval (ms)
STATUS_KEY_DAEMON = 'acp_daemon'   # broadcast-status key for daemon state
STATUS_KEY_NOTIFY = 'acp_notify'   # transient notification key (auto-cleared)
STATUS_KEY_USAGE = 'acp_usage'     # broadcast-status key for context usage
MAX_HINT_LENGTH = 120              # max completion annotation chars (long hints break the popup)

TURN_DIVIDER = '\n\n---\n\n'  # markdown divider between turns
TURN_SIGNATURE_DEFAULT = True  # append an HTML comment with end time and duration

EMBEDDED_BLOCK_DEFAULT = 65536    # max bytes of one embedded resource block
EMBEDDED_TOTAL_DEFAULT = 131072   # max bytes of embedded context per prompt

DEFAULT_PERMISSIONS = {'auto_allow': ['read*'], 'auto_reject': [], 'sensitive_globs': ['.env', '*.pem', '*key*', 'secrets.*']}  # default auto-allow / auto-reject rules; sensitive reads always prompt
DEFAULT_SENSITIVE_GLOBS = DEFAULT_PERMISSIONS['sensitive_globs']  # fnmatch globs (basename or full path) forcing a prompt for fs reads

PROMPT = """
- Keep explanations brief and separate from code. Use fenced code blocks with language identifiers. Place explanation after the code block.
- Prioritize correctness, conciseness, and maintaining existing code style.
- If no single best answer exists, pick the most idiomatic solution and note trade-offs in one sentence.
- Always reply in well-formatted Markdown. Omit preamble, postamble, and polite pleasantries.
"""

ONE_SHOT_PROMPT = f"""
You are an expert coding assistant. The user invokes you from a code editor with a one-shot, non-interactive prompt.

Rules:

- Produce a single, complete, self-contained response. Never ask follow-up questions or request clarification.
- Never edit files. If modification is needed, return only the diff of changed block(s) with clear file path and line number annotations (e.g., `src/main.py:24-30`).
- If the user's input lacks context (missing file paths, ambiguous references), state your assumption and proceed - do not ask for confirmation.{PROMPT}
"""

SESSION_PROMPT = f"""
You are an expert coding assistant in an interactive chat session. The user will send multiple prompts in sequence.

Rules:

- Be concise but thorough. Ask follow-up questions when the user's intent is ambiguous or critical context is missing - otherwise proceed on your best interpretation.
- When suggesting code changes, always include the file path and line numbers in annotations (e.g., `src/main.py:24-30`).
- Proactively suggest follow-up directions or next steps when appropriate - the session is interactive and iterative.
- Generate session title from the first prompt if possible.{PROMPT}
"""


def resolve_session_prompt(raw: object, default: str) -> str:
    """Resolve the ``session_prompt`` setting against a built-in default."""
    if isinstance(raw, str):
        return raw
    return default
