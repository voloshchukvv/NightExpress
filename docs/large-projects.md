# Working with larger projects

## Search and replacement

Use **Edit → Find in project** (`Cmd/Ctrl+Shift+F`) or **Replace in project**
(`Cmd/Ctrl+Shift+H`). Type literal text, optionally match case or whole words, and press
Enter. File filters accept comma-separated globs against relative paths or file names,
for example `*.rs, *.toml` to include files or `generated/*, Cargo.lock` to exclude them.
The replacement is literal too: backslashes are not interpreted as regular expressions.

Search runs in a cancellable background job and uses unsaved editor buffers in preference
to disk. Activate a result to open its exact line and column. **Replace match** changes the
selected occurrence; **Replace all** confirms the preview's file and match counts first.

Open documents receive one undoable replacement per file and remain unsaved. Other files
are saved atomically. Disk snapshots are checked before writing, and the live Monaco buffer
is checked before changing an open document: later edits are preserved. If an I/O error or
cancellation interrupts a multi-file operation, the summary reports the replacements that
completed; the operation is not a transaction across all files. Run search again afterward.

Build and service directories (`target`, `.git`, `.hg`, `.svn`, `node_modules`, `.venv`,
`__pycache__`) are skipped, as are symbolic links, binary files and files above the editor's
2 MiB file limit. The search is bounded to 10,000 candidate files, 10,000 matches and
16 million characters of matching-file snapshots. A truncated preview disables **Replace
all**: narrow the file filters or query first. Search does not interpret `.gitignore` rules;
use the exclusion field for additional generated files.

## Cargo workspaces

Open the folder with the root `Cargo.toml`. Both virtual workspaces and workspaces with a
root package are supported. Local discovery reads explicit members, member globs, excludes,
default members, local path dependencies and inherited workspace dependencies without
downloading crates or resolving a lockfile. Cargo validates the manifests during a build.

Choose an active package when opening a workspace with several members. The choice is
remembered and can be changed through **Build → Workspace package**. The editor tree,
quick open and project search use the workspace root; board metadata, module installation,
formatting and build configuration belong to the active package. `edition.workspace = true`
is honored by rustfmt.

Builds run in the selected package's directory with `--package`, so its `.cargo/config.toml`
and parent Cargo configuration apply. This follows [Cargo's package selection rules](https://doc.rust-lang.org/cargo/reference/workspaces.html#package-selection).
Only the selected package's binary artifacts are considered for flashing; Cargo's actual
artifact path is used, including shared workspace target directories and custom binary names.
Each firmware package should expose one intended firmware binary; selecting among multiple
binary targets within the same package is not provided by this interface.

## Editor benchmark

Run from the repository root:

```sh
.venv/bin/python scripts/benchmark_editor.py --edits 30 --output /tmp/editor-benchmark.json
```

The benchmark opens synthetic Rust documents in real Monaco/QtWebEngine, applies 30
single-character edits at the start of each document and waits for the Python mirror after
each edit. It measures opening, edit round trips, Qt heartbeat gaps and serialized bridge
traffic. It never reads or writes a user's project files.

The before/after JSON captures in [benchmarks](benchmarks/) were measured locally on
2026-11-22 in headless Qt. These are synthetic round trips, not a guarantee of human typing
latency. Opening includes asynchronous model initialization and timings vary between runs.

| File size | Median edit, before | Median edit, after | Bridge traffic, before | Bridge traffic, after |
| --- | ---: | ---: | ---: | ---: |
| 64 KiB | 3.60 ms | 2.88 ms | 2,040,742 bytes | 6,307 bytes |
| 512 KiB | 7.35 ms | 2.19 ms | 16,286,272 bytes | 6,367 bytes |
| 2 MiB | 26.87 ms | 2.63 ms | 65,127,899 bytes | 6,434 bytes |

For the 2 MiB case, p95 edit time decreased from 39.32 ms to 5.20 ms. The largest
observed Qt heartbeat gap decreased from 24.10 ms to 6.07 ms. Traffic counts include bridge
control messages as well as document changes; the measurements use the same 30-edit workload.

The bridge now sends UTF-16 change ranges and inserted text, rather than a full document on
each edit. Python maintains its synchronous text mirror, including non-BMP Unicode,
multi-cursor edits, undo/redo and normalized line endings. Revision tokens reject old
messages after replacement or reopening. Full snapshots are used only for normalization or
resynchronization. Monaco workers remain disabled for the current `file://` integration;
worker-based background language services are a separate follow-up.
