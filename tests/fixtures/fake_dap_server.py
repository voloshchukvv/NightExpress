"""Stand-in for `probe-rs dap-server` (stdio) in tests: the requests a debug session sends, the
events probe-rs sends back.

Run through fake_probe_rs.py: ``python fake_probe_rs.py <scenario> dap-server``.
Scenarios: ``none`` and ``busy`` fail the launch as probe-rs does without a probe or with a
probe in use; any other runs a session over the program in FAKE_DAP_SOURCE (default
src/main.rs of the current directory), with one RTT channel saying hello.
Every request is logged to stderr as ``REQUEST <command> <arguments as JSON>``.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

LAUNCH_ERRORS = {
    "none": "No connected probes were found.",
    "busy": "Failed to open the debug probe. The debug probe is already in use.",
}
THREAD = 0  # probe-rs: one thread per core
# Lines without code in the debug information: probe-rs refuses a breakpoint there (it does not
# move it), as it does on `led.toggle();` in optimised code.
NO_CODE = {1, 25, 28}
LOCALS, REGISTERS, LED, STATICS = 10, 20, 11, 30


class Server:
    def __init__(self, scenario: str) -> None:
        self.scenario = scenario
        self.seq = 0
        self.source = os.environ.get("FAKE_DAP_SOURCE") or os.path.abspath("src/main.rs")
        self.breakpoints: list[int] = []
        self.entry_line = 17  # the first line of main: where an instruction breakpoint stops
        self.entry_breakpoint = False
        self.line = 0  # halted after the reset, before main

    # --- framing ----------------------------------------------------------------------------

    def read(self) -> dict[str, Any] | None:
        stream = sys.stdin.buffer
        length = None
        while True:
            line = stream.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                break
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value)
        return json.loads(stream.read(length or 0))

    def send(self, message: dict[str, Any]) -> None:
        self.seq += 1
        body = json.dumps({"seq": self.seq, **message}).encode()
        sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        sys.stdout.buffer.flush()

    def respond(self, request: dict[str, Any], body: Any = None, error: str | None = None) -> None:
        response: dict[str, Any] = {
            "type": "response",
            "request_seq": request["seq"],
            "command": request["command"],
            "success": error is None,
        }
        if error is not None:
            response["message"] = "cancelled"
            response["body"] = {
                "error": {"format": "{response_message}", "variables": {"response_message": error}}
            }
        elif body is not None:
            response["body"] = body
        self.send(response)

    def event(self, name: str, body: Any = None) -> None:
        self.send({"type": "event", "event": name, "body": body or {}})

    def stopped(self, reason: str, line: int) -> None:
        self.line = line
        self.event("stopped", {"reason": reason, "threadId": THREAD, "allThreadsStopped": True})

    # --- requests ---------------------------------------------------------------------------

    def run(self) -> None:
        while (request := self.read()) is not None:
            command, arguments = request["command"], request.get("arguments") or {}
            sys.stderr.write(f"REQUEST {command} {json.dumps(arguments, sort_keys=True)}\n")
            sys.stderr.flush()
            handler = getattr(self, "on_" + command, None)
            if handler is None:
                self.respond(request, error=f"unsupported request {command}")
                continue
            if handler(request, arguments) is False:
                return

    def on_initialize(self, request: dict, _arguments: dict) -> None:
        self.respond(request, {"supportsConfigurationDoneRequest": True})
        self.event("output", {"category": "console", "output": "Starting stdio DAP session\n"})

    def on_launch(self, request: dict, _arguments: dict) -> None:
        if self.scenario in LAUNCH_ERRORS:
            self.event("output", {"category": "console", "output": LAUNCH_ERRORS[self.scenario]})
            self.respond(request, error=LAUNCH_ERRORS[self.scenario])
            return
        self.respond(request)
        self.event("initialized")

    def on_setBreakpoints(self, request: dict, arguments: dict) -> None:  # noqa: N802
        lines = [b["line"] for b in arguments.get("breakpoints", [])]
        held = [line for line in lines if line not in NO_CODE]
        if arguments.get("source", {}).get("path") == self.source:
            self.breakpoints = sorted(set(held))
        body = [
            {"verified": True, "line": line, "id": i}
            if line not in NO_CODE
            else {"verified": False, "line": line, "reason": "failed",
                   "message": "Cannot set breakpoint here."}
            for i, line in enumerate(lines, 1)
        ]  # fmt: skip
        self.respond(request, {"breakpoints": body})

    def on_setInstructionBreakpoints(self, request: dict, arguments: dict) -> None:  # noqa: N802
        wanted = arguments.get("breakpoints", [])
        self.entry_breakpoint = bool(wanted)
        self.respond(request, {"breakpoints": [{"verified": True} for _ in wanted]})

    def on_configurationDone(self, request: dict, _arguments: dict) -> None:  # noqa: N802
        # haltAfterReset: the core waits at the reset vector, and probe-rs says so twice, as an
        # "exception", around its answer.
        self.stopped("exception", 0)
        self.respond(request)
        self.event("probe-rs-rtt-channel-config", {"channelNumber": 0, "channelName": "defmt"})
        self.stopped("exception", 0)

    def on_rttWindowOpened(self, request: dict, arguments: dict) -> None:  # noqa: N802
        self.respond(request)
        if arguments.get("windowIsOpen"):
            self.event("probe-rs-rtt-data", {"channelNumber": 0, "data": "INFO Hello from RTT\n"})

    def go_on(self) -> None:
        """Run to the next breakpoint after the current line: one in the source, or main's
        instruction breakpoint while main has not started; else the program just runs."""
        candidates = [(line, "breakpoint") for line in self.breakpoints if line > self.line]
        if self.entry_breakpoint and self.line < self.entry_line:
            candidates.append((self.entry_line, "instruction breakpoint"))
        if not candidates and self.breakpoints:  # the loop comes round to the first one
            candidates = [(self.breakpoints[0], "breakpoint")]
        if candidates:
            line, reason = min(candidates)
            self.stopped(reason, line)

    def on_continue(self, request: dict, _arguments: dict) -> None:
        if self.scenario == "locked":  # the core does not run after the reset
            self.respond(request, error="The core is locked up.")
            return
        self.respond(request, {"allThreadsContinued": True})
        self.event("continued", {"threadId": THREAD, "allThreadsContinued": True})
        self.go_on()

    def on_next(self, request: dict, _arguments: dict) -> None:
        self.respond(request)
        self.stopped("step", self.line + 1)
        self.stopped("breakpoint", self.line)  # the same stop reported again

    on_stepIn = on_next  # noqa: N815

    def on_stepOut(self, request: dict, _arguments: dict) -> None:  # noqa: N802
        self.respond(request)
        self.stopped("step", self.entry_line)

    def on_pause(self, request: dict, _arguments: dict) -> None:
        self.respond(request)
        self.stopped("pause", self.line)

    def on_threads(self, request: dict, _arguments: dict) -> None:
        self.respond(request, {"threads": [{"id": THREAD, "name": "Core 0"}]})

    def on_stackTrace(self, request: dict, _arguments: dict) -> None:  # noqa: N802
        frames = [
            {
                "id": 1,
                "name": "blink::__cortex_m_rt_main",
                "source": {"name": "main.rs", "path": self.source},
                "line": self.line,
                "column": 5,
            },
            {
                "id": 2,
                "name": "main",
                "source": {"name": "main.rs", "path": self.source},
                "line": 14,
                "column": 1,
            },
            {"id": 3, "name": "Reset", "line": 0, "column": 0},  # no source: library code
        ]
        self.respond(request, {"stackFrames": frames, "totalFrames": len(frames)})

    def on_scopes(self, request: dict, _arguments: dict) -> None:
        scopes = [  # probe-rs's order: the locals ("Variables") come last
            {"name": "Static", "variablesReference": STATICS, "expensive": False},
            {"name": "Registers", "variablesReference": REGISTERS, "expensive": False},
            {"name": "Variables", "variablesReference": LOCALS, "expensive": False},
        ]
        self.respond(request, {"scopes": scopes})

    def on_variables(self, request: dict, arguments: dict) -> None:
        reference = arguments.get("variablesReference")
        variables = {
            LOCALS: [
                {"name": "led", "value": "Output", "type": "Output<'_>", "variablesReference": LED},
                {
                    "name": "p",
                    "value": "<optimized out>",
                    "type": "Peripherals",
                    "variablesReference": 0,
                },
            ],
            LED: [{"name": "pin", "value": "PC13", "type": "Flex", "variablesReference": 0}],
            REGISTERS: [
                {"name": "R0", "value": "0x00000000", "variablesReference": 0},
                {"name": "PC", "value": "0x08000140", "variablesReference": 0},
            ],
        }.get(reference, [])
        self.respond(request, {"variables": variables})

    def on_disconnect(self, request: dict, _arguments: dict) -> bool:
        self.respond(request)
        self.event("terminated")
        return False


def main(scenario: str) -> None:
    Server(scenario).run()
