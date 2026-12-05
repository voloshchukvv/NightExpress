"""Talking to ``probe-rs dap-server`` over its standard input and output.

The Debug Adapter Protocol (the one VS Code speaks) frames each JSON message with a header:
``Content-Length: N\\r\\n\\r\\n{...}``. :class:`DapFraming` turns the byte stream into messages
and back; :class:`DapClient` runs the server, sends requests and hands back their responses
(by ``request_seq``) and the events the server sends on its own.

probe-rs serves one debug session on stdio and exits with it (``--single-session`` is implied).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from nightexpress.i18n import _
from nightexpress.services.probe_rs import ERROR_HINTS, ProbeRsError, ProbeRsErrorKind
from nightexpress.services.process_runner import LineSplitter

Message = dict[str, Any]
ResponseHandler = Callable[[Message], None]

HEADER_END = b"\r\n\r\n"
LENGTH_HEADER = b"content-length"
# A header longer than this without its end is not DAP: the stream is out of step.
MAX_HEADER = 1024
STOP_GRACE_MS = 2000  # after "disconnect", how long the server may take to exit


class DapProtocolError(Exception):
    """The server sent something that is not a DAP message."""


class DapFraming:
    """Bytes -> messages and messages -> bytes. Data may come in any pieces: a message split
    across reads, or several messages in one."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Message]:
        self._buffer += data
        messages: list[Message] = []
        while True:
            end = self._buffer.find(HEADER_END)
            if end < 0:
                if len(self._buffer) > MAX_HEADER and LENGTH_HEADER not in self._buffer.lower():
                    raise DapProtocolError(f"no DAP header in {bytes(self._buffer[:80])!r}")
                return messages
            length = self._content_length(bytes(self._buffer[:end]))
            start = end + len(HEADER_END)
            if len(self._buffer) < start + length:
                return messages  # the rest of the body comes with the next read
            body = bytes(self._buffer[start : start + length])
            del self._buffer[: start + length]
            try:
                message = json.loads(body)
            except ValueError as exc:
                raise DapProtocolError(f"not JSON: {body[:80]!r}") from exc
            if not isinstance(message, dict):
                raise DapProtocolError(f"not a DAP message: {body[:80]!r}")
            messages.append(message)

    @staticmethod
    def _content_length(header: bytes) -> int:
        for line in header.split(b"\r\n"):
            name, _, value = line.partition(b":")
            if name.strip().lower() == LENGTH_HEADER:
                try:
                    return int(value.strip())
                except ValueError:
                    break
        raise DapProtocolError(f"no Content-Length in {header!r}")

    @staticmethod
    def encode(message: Mapping[str, Any]) -> bytes:
        body = json.dumps(message, separators=(",", ":")).encode("utf-8")
        return b"Content-Length: %d\r\n\r\n" % len(body) + body


def response_error(response: Message) -> str:
    """The text of a failed response: probe-rs puts it in the error's variables."""
    body = response.get("body") or {}
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        variables = error.get("variables") or {}
        text = variables.get("response_message") if isinstance(variables, dict) else None
        if text:
            return str(text)
        if error.get("format"):
            return str(error["format"])
    return str(response.get("message") or "unknown error")


class DapClient(QObject):
    """One ``probe-rs dap-server`` process and the requests sent to it."""

    event = Signal(str, object)  # event name, its body (dict)
    log = Signal(str)  # what the server writes to stderr
    exited = Signal(object)  # ProbeRsError | None: None when it ended after a disconnect

    def __init__(self, search_path: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._search_path = search_path
        self._process: QProcess | None = None
        self._framing = DapFraming()
        self._stderr = LineSplitter()  # lines and characters may be split across reads
        self._seq = 0
        self._pending: dict[int, ResponseHandler | None] = {}
        self._stopping = False
        self._failure: ProbeRsError | None = None
        self._kill_timer = QTimer(self, singleShot=True)
        self._kill_timer.timeout.connect(self._kill)

    @property
    def is_running(self) -> bool:
        return self._process is not None

    def start(self, command: Sequence[str]) -> None:
        """Start the server; ``command`` is how probe-rs is run, e.g. ``("probe-rs",)``."""
        if self._process is not None:
            raise RuntimeError("the DAP server is already running")
        self._framing = DapFraming()
        self._stderr = LineSplitter()
        self._seq = 0
        self._pending.clear()
        self._stopping = False
        self._failure = None
        process = QProcess(self)
        process.setProgram(command[0])
        process.setArguments([*command[1:], "dap-server"])
        if self._search_path:
            env = QProcessEnvironment.systemEnvironment()
            env.insert("PATH", self._search_path)
            process.setProcessEnvironment(env)
        process.readyReadStandardOutput.connect(self._read_stdout)
        process.readyReadStandardError.connect(self._read_stderr)
        process.errorOccurred.connect(self._on_error)
        process.finished.connect(self._on_finished)
        self._process = process
        process.start()

    def request(
        self,
        command: str,
        arguments: Mapping[str, Any] | None = None,
        on_response: ResponseHandler | None = None,
    ) -> int:
        """Send a request; ``on_response`` gets the whole response (check ``success``)."""
        if self._process is None:
            raise RuntimeError("the DAP server is not running")
        self._seq += 1
        message = {"seq": self._seq, "type": "request", "command": command}
        if arguments is not None:
            message["arguments"] = dict(arguments)
        self._pending[self._seq] = on_response
        self._process.write(DapFraming.encode(message))
        return self._seq

    def stop(self) -> None:
        """End the session: ``disconnect`` (the program keeps running on the board), then the
        server exits; it is killed if it does not."""
        if self._process is None or self._stopping:
            return
        self._stopping = True
        self.request("disconnect", {"terminateDebuggee": False, "suspendDebuggee": False})
        self._kill_timer.start(STOP_GRACE_MS)

    def kill(self) -> None:
        """Stop at once (the application is closing)."""
        self._stopping = True
        self._kill()
        if self._process is not None:
            self._process.waitForFinished(1000)

    # --- the process ------------------------------------------------------------------------

    def _read_stdout(self) -> None:
        if self._process is None:
            return
        data = bytes(self._process.readAllStandardOutput().data())
        try:
            messages = self._framing.feed(data)
        except DapProtocolError as exc:
            self._fail(_error(ProbeRsErrorKind.UNKNOWN, str(exc)))
            return
        for message in messages:
            self._dispatch(message)

    def _read_stderr(self) -> None:
        if self._process is None:
            return
        for line in self._stderr.feed(bytes(self._process.readAllStandardError().data())):
            if line.strip():
                self.log.emit(line)

    def _dispatch(self, message: Message) -> None:
        kind = message.get("type")
        if kind == "response":
            handler = self._pending.pop(int(message.get("request_seq", -1)), None)
            if handler is not None:
                handler(message)
        elif kind == "event":
            self.event.emit(str(message.get("event", "")), message.get("body") or {})

    def _fail(self, error: ProbeRsError) -> None:
        if self._failure is None:
            self._failure = error
        self._kill()

    def _kill(self) -> None:
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error is QProcess.ProcessError.FailedToStart and self._process is not None:
            self._failure = _error(ProbeRsErrorKind.NOT_INSTALLED, self._process.errorString())
            self._finish()  # no "finished" follows a process that never started

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._failure is None and not self._stopping:
            self._failure = _error(
                ProbeRsErrorKind.UNKNOWN,
                f"probe-rs dap-server exited ({exit_code}, {exit_status.name})",
            )
        self._finish()

    def _finish(self) -> None:
        if self._process is None:
            return
        self._kill_timer.stop()
        process, self._process = self._process, None
        process.deleteLater()
        self._pending.clear()
        for line in self._stderr.flush():  # what came without a final newline
            if line.strip():
                self.log.emit(line)
        failure, self._failure = self._failure, None
        self.exited.emit(failure)


def _error(kind: ProbeRsErrorKind, details: str) -> ProbeRsError:
    return ProbeRsError(kind, _(ERROR_HINTS[kind]), details)
