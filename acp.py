"""ACP Sublime Text plugin - thin facade."""

# ruff:noqa: F401 - command classes register with Sublime on import (side effects).

from __future__ import annotations

import os
import sys

import sublime_plugin

from .protocol import acp_log

# Sublime only reloads this top-level module on Package Control upgrade, so without
# this `from .modules.commands import ...` below would bind names from the stale cached
# pre-upgrade submodules and fail with ImportError on every new command class.
for _mod in [m for m in sys.modules if m != __name__ and m.startswith(f'{__package__}.')]:
    del sys.modules[_mod]

from .modules import file_walker
from .modules.commands import (
    AcpActionsCommand,
    AcpCheckpointDiffCommand,
    AcpCommand,
    AcpInputCommand,
    AcpInterruptCommand,
    AcpStartCommand,
    AcpStopCommand,
    AcpWindowCleanupListener,
)
from .modules.commands_manual import (
    AcpManualParamsCancelCommand,
    AcpManualParamsListener,
    AcpManualParamsSetTextCommand,
    AcpManualParamsSubmitCommand,
    AcpSendManualRequestCommand,
)
from .modules.commands_switch import (
    AcpForkSessionCommand,
    AcpRenameSessionCommand,
    AcpSwitchModeCommand,
    AcpSwitchModelCommand,
    AcpSwitchSessionCommand,
    AcpSwitchThoughtLevelCommand,
)
from .modules.completions import AcpFileCompletionListener
from .modules.config import STATUS_KEY_DAEMON, STATUS_KEY_USAGE, settings
from .modules.daemon import (
    _stop_daemon,
    _stop_idle_timer,
    clear_unload,
    request_unload,
    stop_all_daemons,
)
from .modules.debug_panel import AcpClearLogPanelCommand, AcpUpdateLogPanelCommand


def _apply_debug_setting() -> None:
    """Sync ``ACP_DEBUG`` env flag from settings (panel-only sink stays registered)."""
    if settings().get('debug', False):
        os.environ['ACP_DEBUG'] = '1'
    else:
        os.environ.pop('ACP_DEBUG', None)


def plugin_loaded():
    """Configure debug mode and clear unload state on plugin load."""
    clear_unload()
    from .modules.debug_panel import init_debug_panel

    init_debug_panel()
    _apply_debug_setting()
    settings().add_on_change('acp_debug', _apply_debug_setting)
    try:
        from .modules.commands import prune_stale_agents

        prune_stale_agents()
    except Exception as exc:
        acp_log('plugin_loaded', f'prune_stale_agents failed: {exc!r}')


def _stop_all_daemons() -> None:
    """Stop every running daemon across all windows (used on plugin unload)."""
    request_unload()
    stop_all_daemons(_stop_daemon, join_timeout=2.0)


def plugin_unloaded():
    """Stop all daemons and clean up on package disable/reload."""
    _stop_idle_timer()
    _stop_all_daemons()
    try:
        from .modules.debug_panel import clear_panel_cache

        clear_panel_cache()
    except Exception as exc:
        acp_log('unload', f'clear_panel_cache failed: {exc!r}')
    try:
        from .modules.broadcast import erase_broadcast_status
        erase_broadcast_status(STATUS_KEY_DAEMON)
        erase_broadcast_status(STATUS_KEY_USAGE)
    except Exception as exc:
        acp_log('unload', f'erase_broadcast_status failed: {exc!r}')
    file_walker.clear_all_caches()


class AcpExitListener(sublime_plugin.EventListener):
    """Guard on hard-quit."""
    def on_exit(self) -> None:
        _stop_all_daemons()
