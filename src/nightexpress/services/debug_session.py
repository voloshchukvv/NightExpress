"""A debug session with probe-rs: the Debug Adapter Protocol in the application's own terms.

Starting one (:meth:`DebugSession.start`):

1. ``initialize``, then ``launch`` with what probe-rs needs: the chip, the probe, the ELF and
   ``flashingConfig`` — probe-rs flashes the program and keeps the core halted after the reset;
2. on the ``initialized`` event: the breakpoints of every file (``setBreakpoints``), an
   instruction breakpoint at main when there are none (the user then sees the program start),
   and ``configurationDone``;
3. the core is still halted after the reset (probe-rs reports that stop, as an "exception",
   once or twice): the session continues by itself, so the program runs to a breakpoint (or
   to main), and the stops of the start are not shown.

probe-rs sets a breakpoint only on a line the debug information has code for, and does not
move it: with optimised code (our templates build even dev with ``opt-level = "s"``) many lines
have none, ``led.toggle();`` among them. So the session tries each line, then the lines after
it one by one, and keeps the first one that holds — the breakpoint moves down to the next line
with code, as in other debuggers (``breakpoints_verified`` says where each one went). One trial
at a time: the core has few hardware breakpoints (4 on a Cortex-M0+, 6 on an M3/M4), and a
running program must not stop on a line nobody chose.

At every stop the session asks for the stack and the scopes of its top frame and reports them
(:class:`DebugStop`); variables are asked for when the user opens them (:meth:`variables`).
The output of the program's RTT channels (defmt decoded by probe-rs) comes as lines (``rtt``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from nightexpress.models.entities import (
    DebugLaunch,
    DebugStop,
    Scope,
    StackFrame,
    Variable,
)
from nightexpress.services.dap_client import DapClient, Message, response_error
from nightexpress.services.probe_rs import ProbeRsError, classify_error

ADAPTER_ID = "probe-rs-debug"
THREAD = 0  # probe-rs: core 0 is thread 0
STACK_DEPTH = 32
SNAP_LINES = 8  # how far down a breakpoint may move to a line with code
# The scope users look for first (probe-rs calls it "Variables"), and the one to show last.
LOCAL_SCOPES = ("variables", "locals", "local")
STATIC_SCOPES = ("static", "statics", "globals")


class DebugSession(QObject):
    started = Signal()  # configured: the program is about to run
    stopped = Signal(object)  # DebugStop
    continued = Signal()
    terminated = Signal(object)  # ProbeRsError | None: None when stopped on purpose
    # Path, {requested line: the line the breakpoint holds on, or None if none near it}
    breakpoints_verified = Signal(object, object)
    output = Signal(str)  # a message of probe-rs
    rtt = Signal(str)  # a line of the program's RTT output

    def __init__(self, client: DapClient | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._client = client or DapClient(parent=self)
        self._client.event.connect(self._on_event)
        self._client.log.connect(self.output)
        self._client.exited.connect(self._on_exited)
        self._launch: DebugLaunch | None = None
        self._breakpoints: dict[Path, tuple[int, ...]] = {}
        self._configured = False
        self._starting = False  # until probe-rs took the first "continue" after the reset
        self._halted = False  # a stop was reported and the program has not run since
        self._error: ProbeRsError | None = None
        self._rtt_partial: dict[int, str] = {}
        self._trials: dict[Path, int] = {}  # path -> the latest round of setting its breakpoints
        # While starting: path -> the round configurationDone waits for (None once sent).
        self._awaiting: dict[Path, int] | None = None

    @property
    def is_active(self) -> bool:
        return self._client.is_running

    # --- the session ------------------------------------------------------------------------

    def start(self, command: Sequence[str], launch: DebugLaunch) -> None:
        """Flash the program and start debugging it; ``command`` runs probe-rs."""
        if self._client.is_running:
            raise RuntimeError("a debug session is already running")
        self._launch = launch
        self._breakpoints = {path: tuple(lines) for path, lines in launch.breakpoints.items()}
        self._configured = False
        self._starting = False
        self._halted = False
        self._error = None
        self._rtt_partial.clear()
        self._client.start(command)
        if not self._client.is_running:
            return  # failed at once (Windows reports it inside start): terminated was emitted
        self._client.request(
            "initialize",
            {
                "clientID": "nightexpress",
                "clientName": "NightExpress",
                "adapterID": ADAPTER_ID,
                "linesStartAt1": True,
                "columnsStartAt1": True,
                "pathFormat": "path",
                "supportsVariableType": True,
            },
            self._on_initialized_response,
        )

    def stop(self) -> None:
        """End the session; the program keeps running on the board."""
        self._client.stop()

    def kill(self) -> None:
        self._client.kill()

    def set_breakpoints(self, path: Path, lines: Iterable[int]) -> None:
        """The breakpoints of a file; sent at once during a session (``breakpoints_verified``
        says where each one holds)."""
        self._breakpoints[path] = tuple(sorted(set(lines)))
        if not self._configured:
            return
        if self._awaiting is not None:  # changed while starting: the program waits for these
            round_ = self._trials.get(path, 0) + 1
            self._awaiting[path] = round_
            self._send_breakpoints(path, lambda: self._placed(path, round_))
        else:
            self._send_breakpoints(path)

    def continue_(self) -> None:
        self._resume("continue")

    def step_over(self) -> None:
        self._resume("next", {"granularity": "line"})

    def step_in(self) -> None:
        self._resume("stepIn", {"granularity": "line"})

    def step_out(self) -> None:
        self._resume("stepOut", {"granularity": "line"})

    def pause(self) -> None:
        if self._configured and not self._starting:
            self._client.request("pause", {"threadId": THREAD})

    def scopes(self, frame: StackFrame, then: Callable[[tuple[Scope, ...]], None]) -> None:
        """The scopes of another frame of the stack (the user picked it)."""
        self._client.request(
            "scopes",
            {"frameId": frame.id},
            lambda response: then(_scopes(response) if response.get("success") else ()),
        )

    def variables(self, reference: int, then: Callable[[tuple[Variable, ...]], None]) -> None:
        """The variables of a scope, or the members of a variable."""
        self._client.request(
            "variables",
            {"variablesReference": reference},
            lambda response: then(_variables(response) if response.get("success") else ()),
        )

    # --- starting ---------------------------------------------------------------------------

    def _on_initialized_response(self, response: Message) -> None:
        if not response.get("success"):
            self._fail(response)
            return
        launch = self._launch
        assert launch is not None
        self._client.request(
            "launch",
            {
                "chip": launch.chip,
                **({"probe": launch.probe} if launch.probe else {}),
                "cwd": str(launch.cwd),
                "flashingConfig": {"flashingEnabled": True, "haltAfterReset": True},
                "coreConfigs": [
                    {
                        "coreIndex": 0,
                        "programBinary": str(launch.elf),
                        "rttEnabled": launch.rtt,
                    }
                ],
                "consoleLogLevel": "Console",
            },
            self._on_launch_response,
        )

    def _on_launch_response(self, response: Message) -> None:
        if not response.get("success"):
            self._fail(response)

    def _configure(self) -> None:
        """The ``initialized`` event: breakpoints, then ``configurationDone``.

        The program must not start before every breakpoint has found its line: the trials go
        one request at a time, so ``configurationDone`` waits until all files are done.
        """
        self._configured = True
        self._starting = True
        paths = list(self._breakpoints)
        # Every file is registered before any is sent: none can finish the start early.
        awaiting = {path: self._trials.get(path, 0) + 1 for path in paths}
        self._awaiting = awaiting
        if not paths:
            self._finish_configuration()
        for path in paths:
            round_ = awaiting[path]
            self._send_breakpoints(path, lambda p=path, r=round_: self._placed(p, r))

    def _placed(self, path: Path, round_: int) -> None:
        """A round of the start ended; a round given up for a newer one does not count."""
        if self._awaiting is None or self._awaiting.get(path) != round_:
            return
        del self._awaiting[path]
        if not self._awaiting:
            self._finish_configuration()

    def _finish_configuration(self) -> None:
        self._awaiting = None
        if not self._client.is_running:
            return
        launch = self._launch
        if launch is not None and launch.entry_address is not None and not self._has_breakpoints:
            self._client.request(
                "setInstructionBreakpoints",
                {"breakpoints": [{"instructionReference": f"0x{launch.entry_address:08X}"}]},
            )
        self._client.request("configurationDone", None, self._on_configured)

    def _on_configured(self, response: Message) -> None:
        if not response.get("success"):
            self._fail(response)
            return
        # Halted after the reset: run on to the first breakpoint (or main).
        self._client.request("continue", {"threadId": THREAD}, self._on_first_continue)
        self.started.emit()

    def _on_first_continue(self, response: Message) -> None:
        if not response.get("success"):
            self._fail(response)  # the core stays halted: "running" would be a lie
            return
        self._starting = False
        self._halted = False

    @property
    def _has_breakpoints(self) -> bool:
        return any(self._breakpoints.values())

    def _send_breakpoints(self, path: Path, done: Callable[[], None] | None = None) -> None:
        """Set the breakpoints of ``path``, each on its line or the next line with code.

        ``done`` runs once when this round ends: finished, or given up for a newer round.
        """
        round_ = self._trials.get(path, 0) + 1
        self._trials[path] = round_  # a newer round makes this one stop
        wanted = list(self._breakpoints.get(path, ()))
        held: list[int] = []  # the lines chosen so far: they stay set during the trials
        moved: dict[int, int | None] = {}
        ended = False

        def end() -> None:
            nonlocal ended
            if not ended:
                ended = True
                if done is not None:
                    done()

        def finish(_response: Message | None = None) -> None:
            if self._trials.get(path) == round_:
                self.breakpoints_verified.emit(path, moved)
            end()

        def next_line() -> None:
            if self._trials.get(path) != round_ or not self._client.is_running:
                end()
                return
            if not wanted:
                if moved:
                    finish()  # probe-rs has just `held`: a refused trial sets nothing
                else:
                    self._request_breakpoints(path, [], finish)  # none left: clear the file
                return
            try_line(wanted.pop(0), 0)

        def try_line(line: int, step: int) -> None:
            candidate = line + step
            if step > SNAP_LINES:
                moved[line] = None
                next_line()
                return
            if candidate in held:  # an earlier breakpoint already holds there
                moved[line] = candidate
                next_line()
                return
            trial = sorted([*held, candidate])

            def answered(response: Message) -> None:
                if self._trials.get(path) != round_:
                    end()
                    return
                if candidate in _verified_lines(response, trial):
                    held.append(candidate)
                    moved[line] = candidate
                    next_line()
                else:
                    try_line(line, step + 1)

            self._request_breakpoints(path, trial, answered)

        next_line()

    def _request_breakpoints(
        self, path: Path, lines: Sequence[int], then: Callable[[Message], None]
    ) -> None:
        self._client.request(
            "setBreakpoints",
            {
                "source": {"name": path.name, "path": str(path)},
                "breakpoints": [{"line": line} for line in lines],
            },
            then,
        )

    # --- running and stopping ---------------------------------------------------------------

    def _resume(self, command: str, arguments: dict[str, Any] | None = None) -> None:
        if not self._configured or self._starting:
            return
        self._halted = False
        self._client.request(command, {"threadId": THREAD, **(arguments or {})})
        self.continued.emit()

    def _on_event(self, name: str, body: dict[str, Any]) -> None:
        if name == "initialized":
            self._configure()
        elif name == "stopped":
            self._on_stopped(body)
        elif name == "continued":
            if not self._starting:
                self._halted = False
                self.continued.emit()
        elif name == "output":
            text = str(body.get("output", "")).rstrip("\n")
            if text and body.get("category") != "telemetry":
                self.output.emit(text)
        elif name == "probe-rs-rtt-channel-config":
            # probe-rs streams a channel once the client says its window is open.
            self._client.request(
                "rttWindowOpened",
                {"channelNumber": body.get("channelNumber", 0), "windowIsOpen": True},
            )
        elif name == "probe-rs-rtt-data":
            self._on_rtt(int(body.get("channelNumber", 0)), str(body.get("data", "")))
        elif name in ("terminated", "exited"):
            self._client.stop()

    def _on_stopped(self, body: dict[str, Any]) -> None:
        if self._starting or self._halted:
            return  # the halt after the reset, or the same stop reported again
        self._halted = True
        reason = str(body.get("reason", ""))
        thread = body.get("threadId", THREAD)

        def stack(response: Message) -> None:
            frames = _frames(response) if response.get("success") else ()
            if not frames:
                self.stopped.emit(DebugStop(reason, (), ()))
                return
            self._client.request(
                "scopes",
                {"frameId": frames[0].id},
                lambda scopes: self.stopped.emit(
                    DebugStop(reason, frames, _scopes(scopes) if scopes.get("success") else ())
                ),
            )

        self._client.request(
            "stackTrace", {"threadId": thread, "startFrame": 0, "levels": STACK_DEPTH}, stack
        )

    def _on_rtt(self, channel: int, data: str) -> None:
        text = self._rtt_partial.pop(channel, "") + data
        *lines, rest = text.split("\n")
        if rest:
            self._rtt_partial[channel] = rest
        for line in lines:
            self.rtt.emit(line.rstrip("\r"))

    # --- the end ----------------------------------------------------------------------------

    def _fail(self, response: Message) -> None:
        if self._error is None:
            self._error = classify_error(response_error(response))
        self._client.kill()

    def _on_exited(self, error: ProbeRsError | None) -> None:
        failure = self._error or error
        self._error = None
        self._configured = False
        self._awaiting = None
        self._starting = False
        self._halted = False
        for channel, rest in list(self._rtt_partial.items()):
            if rest:
                self.rtt.emit(rest)
            del self._rtt_partial[channel]
        self.terminated.emit(failure)


def _verified_lines(response: Message, requested: Sequence[int]) -> set[int]:
    if not response.get("success"):
        return set()
    body = response.get("body") or {}
    return {
        int(answer.get("line") or line)
        for answer, line in zip(body.get("breakpoints", []), requested, strict=False)
        if answer.get("verified")
    }


def held_lines(moved: Mapping[int, int | None]) -> tuple[int, ...]:
    """The lines the breakpoints hold on, from a ``breakpoints_verified`` mapping."""
    return tuple(sorted({n for n in moved.values() if n is not None}))


def _frames(response: Message) -> tuple[StackFrame, ...]:
    frames = []
    for frame in (response.get("body") or {}).get("stackFrames", []):
        source = frame.get("source") or {}
        path = source.get("path")
        frames.append(
            StackFrame(
                id=int(frame.get("id", 0)),
                name=str(frame.get("name", "?")),
                path=Path(path) if path else None,
                line=int(frame.get("line") or 0),
            )
        )
    return tuple(frames)


def _scopes(response: Message) -> tuple[Scope, ...]:
    scopes = [
        Scope(str(scope.get("name", "")), int(scope.get("variablesReference", 0)))
        for scope in (response.get("body") or {}).get("scopes", [])
    ]

    def order(scope: Scope) -> int:
        name = scope.name.lower()
        return 0 if name in LOCAL_SCOPES else 2 if name in STATIC_SCOPES else 1

    return tuple(sorted(scopes, key=order))  # stable: probe-rs's order otherwise


def _variables(response: Message) -> tuple[Variable, ...]:
    return tuple(
        Variable(
            name=str(variable.get("name", "")),
            value=str(variable.get("value", "")),
            type=str(variable.get("type", "")),
            reference=int(variable.get("variablesReference", 0)),
        )
        for variable in (response.get("body") or {}).get("variables", [])
    )
