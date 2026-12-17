"""ACP session management - create, resume, load sessions."""

from __future__ import annotations

import os
from typing import Any

from .connection import ACPError, Connection
from .log import acp_log

STATUS_NEW = 'new'
STATUS_RESUMED = 'resumed'
STATUS_LOADED = 'loaded'
STATUS_FORKED = 'forked'
STATUS_ERROR = 'error'


def _config_options(result: Any) -> list | None:
    """Return the ``configOptions`` list from a session response, or ``None``."""
    if isinstance(result, dict):
        return result.get('configOptions')
    return None


async def new_session(
    conn: Connection,
    base_params: dict[str, Any],
) -> tuple[str | None, str, list | None, str | None]:
    """Create a new ACP session via ``session/new``.

    Args:
        conn: The active connection to the agent.
        base_params: Base parameters including ``cwd`` and ``mcpServers``.

    Returns:
        ``(session_id, STATUS_NEW, config_options, None)`` or
        ``(None, STATUS_NEW, None, None)`` if the agent did not return a
        ``sessionId``.
    """
    result = await conn.send_request('session/new', base_params)
    if not result or not result.get('sessionId'):
        acp_log('session', 'Session setup did not return a sessionId')
        return None, STATUS_NEW, None, None
    return result['sessionId'], STATUS_NEW, _config_options(result), None


async def _fallback_new(
    conn: Connection,
    base_params: dict[str, Any],
    error_msg: str,
) -> tuple[str | None, str, list | None, str | None]:
    """Create a new session as fallback, attaching *error_msg* to the result.

    Wraps :func:`new_session` for the three fallback paths in
    :func:`resolve_session`: the new session is created with *base_params*
    and its (always-``None``) error slot is replaced with *error_msg* so the
    caller knows why the original resume/load attempt was abandoned.
    """
    sid, status, opts, _ = await new_session(conn, base_params)
    return sid, status, opts, error_msg


async def resolve_session(
    conn: Connection,
    agent_caps: dict[str, Any],
    session_id: str | None,
    cwd: str | None,
) -> tuple[str | None, str, list | None, str | None]:
    """Resolve an ACP session, trying resume/load before falling back to new.

    Attempts ``session/resume`` then ``session/load`` (based on agent
    capabilities), falling back to ``session/new`` on failure or when no
    ``session_id`` is provided.

    Args:
        conn: The active connection to the agent.
        agent_caps: Agent capabilities dict from the initialize response.
        session_id: Optional session ID to resume or load.
        cwd: Working directory for the session.

    Returns:
        ``(session_id, status, config_options, error_msg)`` where *status*
        is one of ``STATUS_NEW``, ``STATUS_RESUMED``, or ``STATUS_LOADED``.
        *error_msg* is ``None`` on success, or a human-readable string when
        resume/load failed and a new session was created as fallback.
    """
    base_params: dict[str, Any] = {
        'cwd': cwd or os.getcwd(),
        'mcpServers': [],
    }

    if session_id is not None:
        if supports_resume(agent_caps):
            try:
                result = await conn.send_request('session/resume', {
                    'sessionId': session_id, **base_params,
                })
                return session_id, STATUS_RESUMED, _config_options(result), None
            except ACPError as exc:
                acp_log('session', f'session/resume failed: {exc} - falling back to a new session')
                return await _fallback_new(
                    conn, base_params, f'Could not resume session: {exc}',
                )
        elif supports_load(agent_caps):
            try:
                result = await conn.send_request('session/load', {
                    'sessionId': session_id, **base_params,
                })
                return session_id, STATUS_LOADED, _config_options(result), None
            except ACPError as exc:
                acp_log('session', f'session/load failed: {exc} - falling back to a new session')
                return await _fallback_new(
                    conn, base_params, f'Could not load previous session: {exc}',
                )
        else:
            acp_log('session', 'agent does not support session resume or load - falling back to a new session')
            return await _fallback_new(
                conn, base_params,
                'Agent does not support session resume or load',
            )

    return await new_session(conn, base_params)


async def close_session(conn: Connection, session_id: str) -> None:
    """Close *session_id* to release the agent-side resources it holds.

    Closing keeps the session persisted (per the ACP capability contract), so
    it can still be resumed later; only the active handle is released.
    """
    await conn.send_request('session/close', {'sessionId': session_id})


async def load_session_with_replay(
    conn: Connection,
    session_id: str,
    cwd: str | None,
    on_update: Any,
) -> dict[str, Any] | None:
    """Load *session_id* via ``session/load``, forwarding replay updates.

    Installs *on_update(method, params)* as the temporary notification
    callback while the ``session/load`` request is in flight, so the
    agent's replayed ``session/update`` notifications are captured.
    The persistent callbacks are restored afterwards. Returns the
    ``session/load`` result (carrying the session's ``configOptions``)
    or ``None`` when the agent returned no result.
    """
    base_params: dict[str, Any] = {
        'sessionId': session_id,
        'cwd': cwd or os.getcwd(),
        'mcpServers': [],
    }
    async with conn.swap_callbacks(on_update, conn.request_callback):
        result = await conn.send_request('session/load', base_params, stream=True)
    return result if isinstance(result, dict) else None


def supports_resume(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/resume`` support."""
    sess_caps = (agent_caps or {}).get('sessionCapabilities') or {}
    return isinstance(sess_caps.get('resume'), dict)


def supports_load(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/load`` support."""
    return bool((agent_caps or {}).get('loadSession'))


def supports_resume_or_load(agent_caps: dict | None) -> bool:
    """Return whether the agent supports resuming or loading a session."""
    return supports_resume(agent_caps) or supports_load(agent_caps)


def supports_embedded_context(agent_caps: dict | None) -> bool:
    """Return whether the agent accepts ``resource`` (embedded) prompt blocks."""
    prompt_caps = (agent_caps or {}).get('promptCapabilities') or {}
    return prompt_caps.get('embeddedContext') is True


def supports_list(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/list`` support."""
    sess_caps = (agent_caps or {}).get('sessionCapabilities') or {}
    return isinstance(sess_caps.get('list'), dict)


def supports_close(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/close`` support."""
    sess_caps = (agent_caps or {}).get('sessionCapabilities') or {}
    return isinstance(sess_caps.get('close'), dict)


def supports_delete(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/delete`` support."""
    sess_caps = (agent_caps or {}).get('sessionCapabilities') or {}
    return isinstance(sess_caps.get('delete'), dict)


def supports_fork(agent_caps: dict | None) -> bool:
    """Return whether the agent advertises ``session/fork`` support."""
    caps = agent_caps or {}
    sess_caps = caps.get('sessionCapabilities') or {}
    if isinstance(sess_caps.get('fork'), dict):
        return True

    legacy = caps.get('session') or {}
    return isinstance(legacy.get('fork'), dict)


async def fork_session(
    conn: Connection,
    session_id: str,
    cwd: str | None,
) -> tuple[str | None, str, list | None, str | None]:
    """Fork *session_id* via the unstable ``session/fork`` method.

    Args:
        conn: The active connection to the agent.
        session_id: ID of the session to fork.
        cwd: Working directory for the forked session.

    Returns:
        ``(new_session_id, STATUS_FORKED, config_options, None)`` or
        ``(None, STATUS_FORKED, None, None)`` if the agent did not return
        a ``sessionId``.
    """
    result = await conn.send_request('session/fork', {
        'sessionId': session_id,
        'cwd': cwd or os.getcwd(),
        'mcpServers': [],
    })
    if not result or not result.get('sessionId'):
        acp_log('session', 'Session fork did not return a sessionId')
        return None, STATUS_FORKED, None, None
    return result['sessionId'], STATUS_FORKED, _config_options(result), None


async def list_sessions(
    conn: Connection,
    cwd: str | None = None,
    cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """List existing sessions via ``session/list``.

    Args:
        conn: The active connection to the agent.
        cwd: Optional working directory filter.
        cursor: Optional pagination cursor from a previous response.

    Returns:
        ``(sessions, next_cursor)`` where *sessions* is a list of session
        info dicts and *next_cursor* is the opaque pagination token or
        ``None`` when there are no more pages.
    """
    params: dict[str, Any] = {}
    if cwd is not None:
        params['cwd'] = cwd
    if cursor is not None:
        params['cursor'] = cursor
    result = await conn.send_request('session/list', params)
    if not result:
        return [], None
    sessions = result.get('sessions') or []
    return sessions, result.get('nextCursor')
