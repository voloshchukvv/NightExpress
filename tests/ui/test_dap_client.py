"""DapClient against the fake `probe-rs dap-server`: requests, responses, events, exit."""

from __future__ import annotations

import sys
from pathlib import Path

from nightexpress.services.dap_client import DapClient
from nightexpress.services.probe_rs import ProbeRsErrorKind

FAKE_PROBE_RS = str(Path(__file__).resolve().parents[1] / "fixtures" / "fake_probe_rs.py")


def command(scenario: str = "one") -> tuple[str, ...]:
    return (sys.executable, FAKE_PROBE_RS, scenario)


def test_requests_get_their_responses_and_events_arrive(qtbot) -> None:
    client = DapClient()
    events: list[str] = []
    client.event.connect(lambda name, _body: events.append(name))
    responses: list[dict] = []
    client.start(command())
    client.request("initialize", {"adapterID": "probe-rs-debug"}, responses.append)
    client.request("launch", {}, responses.append)
    qtbot.waitUntil(lambda: len(responses) == 2 and "initialized" in events)
    assert [r["command"] for r in responses] == ["initialize", "launch"]
    assert all(r["success"] for r in responses)

    with qtbot.waitSignal(client.exited) as exited:
        client.stop()
    assert exited.args == [None]  # ended on purpose
    assert not client.is_running and "terminated" in events


def test_a_failed_request_says_why(qtbot) -> None:
    client = DapClient()
    responses: list[dict] = []
    client.start(command("none"))
    client.request("initialize", {}, responses.append)
    client.request("launch", {}, responses.append)
    qtbot.waitUntil(lambda: len(responses) == 2)
    assert not responses[1]["success"]
    client.kill()


def test_a_missing_probe_rs(qtbot) -> None:
    client = DapClient()
    with qtbot.waitSignal(client.exited) as exited:
        client.start(("/nonexistent/probe-rs",))
    assert exited.args[0].kind is ProbeRsErrorKind.NOT_INSTALLED


def test_an_unexpected_exit_is_an_error(qtbot) -> None:
    client = DapClient()
    with qtbot.waitSignal(client.exited) as exited:
        client.start((sys.executable, "-c", "import sys; sys.exit(3)"))
    assert exited.args[0].kind is ProbeRsErrorKind.UNKNOWN
