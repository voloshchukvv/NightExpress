#!/usr/bin/env python3
"""Measure real Monaco/Qt edit round trips and bridge traffic on firmware-sized files.

Run with .venv/bin/python scripts/benchmark_editor.py --output /tmp/editor-benchmark.json
The benchmark uses synthetic Rust in memory and never opens or saves a user's files.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-logging --log-level=3")

from PySide6 import __version__ as qt_binding_version
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from nightexpress.services.theme_catalog import ThemeCatalog
from nightexpress.views.editor.monaco_editor import MonacoEditor, monaco_installed
from nightexpress.views.theme import palette


def wait_for(predicate, timeout_ms: int = 30_000) -> None:
    if predicate():
        return
    loop = QEventLoop()
    poll = QTimer(interval=1)
    poll.timeout.connect(lambda: loop.quit() if predicate() else None)
    deadline = QTimer(singleShot=True, interval=timeout_ms)
    deadline.timeout.connect(loop.quit)
    poll.start()
    deadline.start()
    loop.exec()
    poll.stop()
    deadline.stop()
    if not predicate():
        raise TimeoutError("editor benchmark timed out")


def javascript(editor: MonacoEditor, source: str):
    values = []
    editor._page.runJavaScript(source, values.append)
    wait_for(lambda: bool(values))
    return values[0]


def benchmark(sizes: list[int], edits: int) -> dict:
    if not monaco_installed():
        raise RuntimeError("run scripts/fetch_monaco.py first")
    app = QApplication.instance() or QApplication([])
    palette.set_current(ThemeCatalog.load().default)
    editor = MonacoEditor()
    editor.resize(1000, 700)
    editor.show()
    wait_for(lambda: editor.is_ready)
    results = []
    try:
        for size in sizes:
            path = Path(f"/benchmark/{size}-kib.rs")
            line = "// telemetry sample\nfn sample() { let value: u32 = 42; }\n"
            source = (line * ((size * 1024 // len(line)) + 1))[: size * 1024]
            start = time.perf_counter()
            editor.open_document(path, source)
            javascript(editor, "monaco.editor.getEditors()[0].getModel().getValueLength()")
            open_ms = (time.perf_counter() - start) * 1000
            # Instrument the actual payload sent over QWebChannel, whichever protocol is used.
            javascript(
                editor,
                """(() => {
              window.benchmarkBytes = 0;
              const bridge = qt.webChannelTransport;
              window.benchmarkSend = bridge.send;
              bridge.send = function(message) {
                window.benchmarkBytes += new TextEncoder().encode(message).length;
                return window.benchmarkSend.call(this, message);
              };
              return true;
            })()""",
            )
            latencies = []
            gaps = []
            previous_tick = [time.perf_counter()]

            def tick(gaps=gaps, previous_tick=previous_tick) -> None:
                now = time.perf_counter()
                gaps.append((now - previous_tick[0]) * 1000)
                previous_tick[0] = now

            heartbeat = QTimer(interval=5)
            heartbeat.timeout.connect(tick)
            heartbeat.start()
            for index in range(edits):
                expected = "x" * (index + 1) + source
                start = time.perf_counter()
                editor._page.runJavaScript(
                    "monaco.editor.getEditors()[0].getModel().applyEdits("
                    "[{range:new monaco.Range(1,1,1,1),text:'x'}])"
                )
                wait_for(lambda path=path, expected=expected: editor.text(path) == expected)
                latencies.append((time.perf_counter() - start) * 1000)
            heartbeat.stop()
            traffic = javascript(editor, "window.benchmarkBytes")
            javascript(editor, "(qt.webChannelTransport.send = window.benchmarkSend, true)")
            results.append(
                {
                    "size_kib": size,
                    "edits": edits,
                    "open_ms": round(open_ms, 2),
                    "edit_median_ms": round(statistics.median(latencies), 2),
                    "edit_p95_ms": round(sorted(latencies)[int((len(latencies) - 1) * 0.95)], 2),
                    "max_qt_heartbeat_gap_ms": round(max(gaps, default=0), 2),
                    "bridge_bytes": traffic,
                }
            )
            editor.close_document(path)
            javascript(editor, "true")
    finally:
        editor.close()
        editor.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
    return {
        "measurements": results,
        "note": "Synthetic edits, headless Qt; not human typing latency.",
        "environment": {
            "os": platform.system(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "pyside6": qt_binding_version,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes-kib", default="64,512,2048")
    parser.add_argument("--edits", type=int, default=50)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    sizes = [int(size) for size in args.sizes_kib.split(",")]
    if not sizes or min(sizes) < 1 or args.edits < 1:
        parser.error("sizes and edits must be positive")
    report = benchmark(sizes, args.edits)
    text = json.dumps(report, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
