"""What a debug session works with: where to start, where it stopped, what it shows."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class DebugState(Enum):
    IDLE = "idle"  # no session
    BUILDING = "building"  # F5 pressed: the program is being built
    STARTING = "starting"  # probe-rs flashes the board and sets the breakpoints
    RUNNING = "running"
    STOPPED = "stopped"  # at a breakpoint, after a step or a pause

    @property
    def in_session(self) -> bool:
        return self in (DebugState.STARTING, DebugState.RUNNING, DebugState.STOPPED)


@dataclass(frozen=True)
class DebugLaunch:
    """Everything probe-rs needs to flash the program and start debugging it."""

    elf: Path
    chip: str  # probe-rs chip name
    probe: str | None  # probe-rs selector; None: the only one connected
    cwd: Path  # the project folder
    rtt: bool  # the program has an RTT control block: show its output
    breakpoints: Mapping[Path, tuple[int, ...]] = field(default_factory=dict)
    # Where main starts (its first instruction): the session stops there when no breakpoint is
    # set, so that the user sees the program at the start. None: run until a breakpoint.
    entry_address: int | None = None


@dataclass(frozen=True)
class StackFrame:
    id: int  # the debug adapter's id, for its scopes
    name: str  # the function, e.g. "blink::__cortex_m_rt_main"
    path: Path | None  # None: no source (library or startup code)
    line: int  # 1-based; 0 when unknown


@dataclass(frozen=True)
class Scope:
    name: str  # "Locals", "Registers", "Static"…
    reference: int  # what to ask for its variables


@dataclass(frozen=True)
class Variable:
    name: str
    value: str
    type: str
    reference: int  # 0: nothing inside; else what to ask for its members

    @property
    def has_children(self) -> bool:
        return self.reference > 0


@dataclass(frozen=True)
class DebugStop:
    reason: str  # "breakpoint", "step", "pause", "instruction breakpoint", "exception"…
    frames: tuple[StackFrame, ...]
    scopes: tuple[Scope, ...]  # of the top frame

    @property
    def top(self) -> StackFrame | None:
        return self.frames[0] if self.frames else None
