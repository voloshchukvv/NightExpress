"""DebugSession against the fake `probe-rs dap-server`: starting, stopping, stepping, the stack,
variables, RTT and the errors of probe-rs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from nightexpress.models.entities import DebugLaunch, DebugStop, Variable
from nightexpress.services.dap_client import DapClient
from nightexpress.services.debug_session import DebugSession
from nightexpress.services.probe_rs import ProbeRsErrorKind

FAKE_PROBE_RS = str(Path(__file__).resolve().parents[1] / "fixtures" / "fake_probe_rs.py")


class Env:
    def __init__(self, qtbot, tmp_path: Path, monkeypatch, scenario: str = "one") -> None:
        self.qtbot = qtbot
        self.main = tmp_path / "src" / "main.rs"
        self.main.parent.mkdir()
        self.main.write_text("fn main() {}\n")
        monkeypatch.setenv("FAKE_DAP_SOURCE", str(self.main))
        self.client = DapClient()
        self.requests: list[tuple[str, dict]] = []
        self.client.log.connect(self._log)
        self.session = DebugSession(self.client)
        self.stops: list[DebugStop] = []
        self.session.stopped.connect(self.stops.append)
        self.rtt: list[str] = []
        self.session.rtt.connect(self.rtt.append)
        self.verified: dict[Path, dict[int, int | None]] = {}
        self.session.breakpoints_verified.connect(self.verified.__setitem__)
        self.command = (sys.executable, FAKE_PROBE_RS, scenario)

    def _log(self, line: str) -> None:
        if line.startswith("REQUEST "):
            _, command, arguments = line.split(" ", 2)
            self.requests.append((command, json.loads(arguments)))

    def launch(self, breakpoints: tuple[int, ...] = (), entry: int | None = 0x08000320):
        return DebugLaunch(
            elf=self.main.parent.parent / "blink.elf",
            chip="STM32F103C6",
            probe="0483:3748:ABC",
            cwd=self.main.parent.parent,
            rtt=True,
            breakpoints={self.main: breakpoints} if breakpoints else {},
            entry_address=entry,
        )

    def wait_stops(self, count: int) -> DebugStop:
        self.qtbot.waitUntil(lambda: len(self.stops) >= count)
        return self.stops[-1]

    def commands(self) -> list[str]:
        return [command for command, _ in self.requests]


@pytest.fixture
def env(qtbot, tmp_path, monkeypatch) -> Env:
    environment = Env(qtbot, tmp_path, monkeypatch)
    yield environment
    environment.session.kill()


def test_without_breakpoints_it_stops_at_main(env: Env) -> None:
    env.session.start(env.command, env.launch())
    stop = env.wait_stops(1)
    assert stop.reason == "instruction breakpoint"
    assert stop.top is not None and stop.top.path == env.main and stop.top.line == 17
    assert [frame.name for frame in stop.frames][:2] == ["blink::__cortex_m_rt_main", "main"]
    assert stop.frames[2].path is None  # startup code has no source
    # The locals first, though probe-rs lists them last.
    assert [scope.name for scope in stop.scopes] == ["Variables", "Registers", "Static"]
    # The halt after the reset (reported twice, as an "exception") is passed over.
    assert len(env.stops) == 1

    launch = dict(env.requests)["launch"]
    assert launch["chip"] == "STM32F103C6" and launch["probe"] == "0483:3748:ABC"
    assert launch["flashingConfig"] == {"flashingEnabled": True, "haltAfterReset": True}
    assert launch["coreConfigs"][0]["rttEnabled"] is True
    assert dict(env.requests)["setInstructionBreakpoints"] == {
        "breakpoints": [{"instructionReference": "0x08000320"}]
    }
    order = env.commands()
    assert order.index("setInstructionBreakpoints") < order.index("configurationDone")


def test_breakpoints_are_set_before_the_program_runs(env: Env) -> None:
    env.session.start(env.command, env.launch(breakpoints=(1, 23)))
    stop = env.wait_stops(1)
    assert stop.reason == "breakpoint" and stop.top.line == 2  # line 1 moved down to code
    assert env.verified[env.main] == {1: 2, 23: 23}
    assert "setInstructionBreakpoints" not in env.commands()  # breakpoints: no stop at main
    order = env.commands()
    assert order.index("setBreakpoints") < order.index("configurationDone")

    env.session.continue_()
    assert env.wait_stops(2).top.line == 23


def test_stepping_and_pausing(env: Env) -> None:
    env.session.start(env.command, env.launch())
    env.wait_stops(1)
    continued: list[bool] = []
    env.session.continued.connect(lambda: continued.append(True))
    env.session.step_over()
    assert env.wait_stops(2).top.line == 18 and continued
    assert len(env.stops) == 2  # the stop reported twice is shown once
    env.session.step_in()
    assert env.wait_stops(3).top.line == 19
    env.session.step_out()
    assert env.wait_stops(4).reason == "step"
    env.session.continue_()  # no breakpoint ahead: the program runs until paused
    env.session.pause()
    assert env.wait_stops(5).reason == "pause"
    assert [c for c in env.commands() if c in ("next", "stepIn", "stepOut", "pause")] == [
        "next",
        "stepIn",
        "stepOut",
        "pause",
    ]


def test_breakpoints_change_during_the_session(env: Env) -> None:
    env.session.start(env.command, env.launch())
    env.wait_stops(1)
    env.session.set_breakpoints(env.main, [30, 25, 30])
    # 25 has no code: the breakpoint goes to 26; the trial breakpoints are gone again.
    env.qtbot.waitUntil(lambda: env.verified.get(env.main) == {25: 26, 30: 30})
    last = [args for command, args in env.requests if command == "setBreakpoints"][-1]
    assert [b["line"] for b in last["breakpoints"]] == [26, 30]
    env.session.continue_()
    assert env.wait_stops(2).top.line == 26


def test_variables_open_on_demand(env: Env) -> None:
    env.session.start(env.command, env.launch())
    stop = env.wait_stops(1)
    found: list[tuple[Variable, ...]] = []
    env.session.variables(stop.scopes[0].reference, found.append)
    env.qtbot.waitUntil(lambda: bool(found))
    led, p = found[0]
    assert (led.name, led.type, led.has_children) == ("led", "Output<'_>", True)
    assert p.value == "<optimized out>" and not p.has_children
    env.session.variables(led.reference, found.append)
    env.qtbot.waitUntil(lambda: len(found) == 2)
    assert found[1][0].value == "PC13"


def test_rtt_output_comes_as_lines(env: Env) -> None:
    env.session.start(env.command, env.launch())
    env.qtbot.waitUntil(lambda: env.rtt == ["INFO Hello from RTT"])
    assert dict(env.requests)["rttWindowOpened"] == {"channelNumber": 0, "windowIsOpen": True}


def test_stop_ends_the_session_and_leaves_the_program_running(env: Env) -> None:
    env.session.start(env.command, env.launch())
    env.wait_stops(1)
    with env.qtbot.waitSignal(env.session.terminated) as ended:
        env.session.stop()
    assert ended.args == [None] and not env.session.is_active
    assert dict(env.requests)["disconnect"]["terminateDebuggee"] is False


@pytest.mark.parametrize(
    ("scenario", "kind"),
    [("none", ProbeRsErrorKind.PROBE_NOT_FOUND), ("busy", ProbeRsErrorKind.PROBE_UNAVAILABLE)],
)
def test_probe_rs_errors_end_the_session(qtbot, tmp_path, monkeypatch, scenario, kind) -> None:
    env = Env(qtbot, tmp_path, monkeypatch, scenario)
    with qtbot.waitSignal(env.session.terminated, timeout=5000) as ended:
        env.session.start(env.command, env.launch())
    assert ended.args[0].kind is kind
    assert not env.stops


def test_snapping_tries_one_line_at_a_time(env: Env) -> None:
    """The core has few hardware breakpoints, and a running program must not stop on a trial
    line: never more than the breakpoints found so far plus one trial."""
    env.session.start(env.command, env.launch(breakpoints=(1, 25, 28)))
    env.wait_stops(1)
    assert env.verified[env.main] == {1: 2, 25: 26, 28: 29}
    trials = [args["breakpoints"] for command, args in env.requests if command == "setBreakpoints"]
    # Lines 1, 25 and 28 are each refused once, then held one line lower.
    assert [len(trial) for trial in trials] == [1, 1, 2, 2, 3, 3]
    assert [b["line"] for b in trials[-1]] == [2, 26, 29]
    # Every trial is answered before the program starts: it stops at line 2 with all three set.
    order = env.commands()
    last_trial = len(order) - 1 - order[::-1].index("setBreakpoints")
    assert last_trial < order.index("configurationDone")
    assert env.stops[0].top.line == 2


def test_breakpoints_changed_while_starting_are_set_before_the_program_runs(env: Env) -> None:
    """A breakpoint added during the trials of the start must not be left behind."""
    from PySide6.QtCore import QTimer

    added: list[bool] = []

    def on_log(line: str) -> None:
        if line.startswith("REQUEST setBreakpoints") and not added:
            added.append(True)  # once, after the first trial went out
            QTimer.singleShot(0, lambda: env.session.set_breakpoints(env.main, (1, 23, 25)))

    env.client.log.connect(on_log)
    env.session.start(env.command, env.launch(breakpoints=(1, 25)))
    env.wait_stops(1)
    env.qtbot.waitUntil(lambda: 23 in env.verified.get(env.main, {}))
    order = env.commands()
    last_trial = len(order) - 1 - order[::-1].index("setBreakpoints")
    assert last_trial < order.index("configurationDone")
    assert env.verified[env.main] == {1: 2, 23: 23, 25: 26}


def test_a_core_that_does_not_run_after_the_reset_ends_the_session(qtbot, tmp_path, monkeypatch):
    env = Env(qtbot, tmp_path, monkeypatch, "locked")
    with qtbot.waitSignal(env.session.terminated, timeout=5000) as ended:
        env.session.start(env.command, env.launch())
    assert ended.args[0] is not None  # an error, not "finished"
    assert not env.stops


def test_clearing_every_breakpoint_of_a_file(env: Env) -> None:
    env.session.start(env.command, env.launch(breakpoints=(23,)))
    env.wait_stops(1)
    env.session.set_breakpoints(env.main, [])
    env.qtbot.waitUntil(lambda: env.verified.get(env.main) == {})
    last = [args for command, args in env.requests if command == "setBreakpoints"][-1]
    assert last["breakpoints"] == []


def test_probe_rs_failing_inside_start_ends_the_session(env: Env, qtbot) -> None:
    """Windows reports a program that cannot start inside QProcess.start(): the session must not
    send requests to a server that is already gone."""
    from PySide6.QtCore import QProcess

    start = env.client.start

    def failing_at_once(command):
        start(command)
        env.client._on_error(QProcess.ProcessError.FailedToStart)

    env.client.start = failing_at_once
    with qtbot.waitSignal(env.session.terminated) as ended:
        env.session.start(env.command, env.launch())
    assert ended.args[0] is not None and env.requests == []
