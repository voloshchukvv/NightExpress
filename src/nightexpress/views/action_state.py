"""Which menu actions are available: one rule table instead of toggles spread over the window.

MainWindow keeps three facts (a project is open, a build or upload runs, the debugger state)
and applies ``action_states`` whenever one of them changes. Pure Python, so the rules can be
tested without widgets.
"""

from __future__ import annotations

from dataclasses import dataclass

from nightexpress.models.entities import DebugState

# Need an open project and nothing more.
PROJECT_ACTIONS = (
    "save",
    "save_all",
    "close_project",
    "reveal",
    "external_terminal",
    "format",
    "new_file",
    "quick_open",
    "close_tab",
    "next_tab",
    "previous_tab",
    "project_search",
    "project_replace",
    "toggle_breakpoint",
    "clear_breakpoints",
)
# Also need the target folder and the probe to themselves: no build or upload running and no
# debug session. Shortcuts pressed inside the editor bypass the menu, so MainWindow checks
# these against the debug session again before running them.
EXCLUSIVE_ACTIONS = (
    "verify",
    "upload",
    "clean",
    "change_board",
    "add_module",
    "workspace_package",
)
STEP_ACTIONS = ("step_over", "step_in", "step_out")
SESSION_ACTIONS = ("debug_restart", "debug_stop")


@dataclass(frozen=True)
class ActionContext:
    has_project: bool = False
    busy: bool = False  # a build, upload or clean is running
    debug: DebugState = DebugState.IDLE


def action_states(context: ActionContext) -> dict[str, bool]:
    """Enabled flag of every action whose availability depends on the context."""
    in_session = context.debug.in_session
    stopped = context.debug is DebugState.STOPPED
    free = context.has_project and not context.busy and not in_session
    states = dict.fromkeys(PROJECT_ACTIONS, context.has_project)
    states.update(dict.fromkeys(EXCLUSIVE_ACTIONS, free))
    states.update(dict.fromkeys(STEP_ACTIONS, stopped))
    states.update(dict.fromkeys(SESSION_ACTIONS, in_session))
    states["stop"] = context.busy
    states["debug_start"] = context.has_project and (not in_session or stopped)
    states["debug_pause"] = context.debug is DebugState.RUNNING
    return states
