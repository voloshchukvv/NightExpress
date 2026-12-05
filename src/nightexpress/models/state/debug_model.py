"""State of debugging: the session, where it stopped and the breakpoints of the project."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from PySide6.QtCore import Signal

from nightexpress.models.entities import DebugState, DebugStop
from nightexpress.models.state.base import ObservableModel


class DebugModel(ObservableModel):
    state_changed = Signal(object)  # DebugState
    stop_changed = Signal(object)  # DebugStop | None: where the program stands now
    breakpoints_changed = Signal(object)  # Path: its breakpoints (or which of them hold) changed

    def __init__(self) -> None:
        super().__init__()
        self._state = DebugState.IDLE
        self._stop: DebugStop | None = None
        self._breakpoints: dict[Path, tuple[int, ...]] = {}
        # Lines that hold a breakpoint in the running program (probe-rs said so); absent: unknown.
        self._verified: dict[Path, tuple[int, ...]] = {}

    # --- the session ------------------------------------------------------------------------

    @property
    def state(self) -> DebugState:
        return self._state

    def set_state(self, state: DebugState) -> None:
        if state is not DebugState.STOPPED:
            self.set_stop(None)
        if not state.in_session:
            self._forget_verified()
        self._update("_state", state, self.state_changed)

    @property
    def stop(self) -> DebugStop | None:
        return self._stop

    def set_stop(self, stop: DebugStop | None) -> None:
        self._update("_stop", stop, self.stop_changed)

    # --- breakpoints ------------------------------------------------------------------------

    @property
    def breakpoints(self) -> Mapping[Path, tuple[int, ...]]:
        return dict(self._breakpoints)

    def lines(self, path: Path) -> tuple[int, ...]:
        return self._breakpoints.get(path, ())

    def verified(self, path: Path) -> tuple[int, ...] | None:
        """Which breakpoints of ``path`` hold in the running program; None outside a session."""
        return self._verified.get(path)

    def toggle(self, path: Path, line: int) -> bool:
        """Set or clear a breakpoint; True if it is set now."""
        lines = set(self.lines(path))
        lines.symmetric_difference_update({line})
        self.set_lines(path, lines)
        return line in lines

    def set_lines(self, path: Path, lines: Iterable[int]) -> None:
        ordered = tuple(sorted(set(lines)))
        if ordered == self.lines(path):
            return
        if ordered:
            self._breakpoints[path] = ordered
        else:
            self._breakpoints.pop(path, None)
        self.breakpoints_changed.emit(path)

    def set_all(self, breakpoints: Mapping[Path, Iterable[int]]) -> None:
        """Replace every breakpoint (another project was opened)."""
        old = set(self._breakpoints)
        self._breakpoints = {
            path: tuple(sorted(set(lines))) for path, lines in breakpoints.items() if lines
        }
        self._verified.clear()
        for path in old | set(self._breakpoints):
            self.breakpoints_changed.emit(path)

    def set_verified(self, path: Path, lines: Iterable[int]) -> None:
        self._verified[path] = tuple(sorted(set(lines)))
        self.breakpoints_changed.emit(path)

    def _forget_verified(self) -> None:
        paths, self._verified = list(self._verified), {}
        for path in paths:
            self.breakpoints_changed.emit(path)
