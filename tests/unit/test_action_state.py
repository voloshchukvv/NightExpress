"""The availability rules of the menu actions, without a window."""

from __future__ import annotations

import pytest

from nightexpress.models.entities import DebugState
from nightexpress.views.action_state import (
    EXCLUSIVE_ACTIONS,
    PROJECT_ACTIONS,
    SESSION_ACTIONS,
    STEP_ACTIONS,
    ActionContext,
    action_states,
)


def enabled(**context) -> set[str]:
    return {name for name, on in action_states(ActionContext(**context)).items() if on}


def test_without_a_project_nothing_project_related_is_available() -> None:
    assert enabled() == set()
    assert enabled(busy=True) == {"stop"}


def test_an_open_project_enables_editing_building_and_debugging() -> None:
    assert enabled(has_project=True) == {*PROJECT_ACTIONS, *EXCLUSIVE_ACTIONS, "debug_start"}


def test_a_build_blocks_the_exclusive_actions_and_allows_stop() -> None:
    assert enabled(has_project=True, busy=True) == {*PROJECT_ACTIONS, "stop", "debug_start"}


@pytest.mark.parametrize(
    ("state", "debug_actions"),
    [
        (DebugState.BUILDING, {"debug_start"}),
        (DebugState.STARTING, set(SESSION_ACTIONS)),
        (DebugState.RUNNING, {"debug_pause", *SESSION_ACTIONS}),
        (DebugState.STOPPED, {"debug_start", *STEP_ACTIONS, *SESSION_ACTIONS}),
    ],
)
def test_debug_session_holds_the_probe(state: DebugState, debug_actions: set[str]) -> None:
    on = enabled(has_project=True, debug=state)
    assert on - set(PROJECT_ACTIONS) == debug_actions | (
        set() if state.in_session else set(EXCLUSIVE_ACTIONS)
    )


def test_the_groups_do_not_overlap() -> None:
    groups = [PROJECT_ACTIONS, EXCLUSIVE_ACTIONS, STEP_ACTIONS, SESSION_ACTIONS]
    names = [name for group in groups for name in group]
    assert len(names) == len(set(names))
