// Bridge between the Monaco editor and the Python MonacoEditor widget.
// Python -> JS: calls window.stmr.<method>(...) via runJavaScript.
// JS -> Python: calls slots of the `bridge` object exposed through QWebChannel.
(function () {
  'use strict';

  const models = new Map(); // path -> monaco.editor.ITextModel
  const needsTop = new Set(); // documents opened while the editor had no size yet
  let bridge = null;
  let editor = null;
  let activePath = null;
  let minimapWanted = true; // the user's setting; a narrow editor hides the minimap anyway
  // Debugger marks. Python decides what they are; this file only draws them. The wanted state
  // is kept per document, also for documents that are closed or not opened yet.
  const breakpoints = new Map(); // path -> { lines: [int], verified: [int] }
  const breakpointIds = new Map(); // path -> decoration ids in that document's model
  const executionIds = new Map(); // path -> decoration ids of the current-line mark
  let execution = null; // { path, line } where the debugger stopped

  const MINIMAP_MIN_WIDTH = 640; // px of editor width below which the minimap hides
  const SEVERITY = { error: 8, warning: 4, note: 2, help: 1 }; // monaco.MarkerSeverity

  function defineToml(monaco) {
    monaco.languages.register({ id: 'toml', extensions: ['.toml'], aliases: ['TOML'] });
    monaco.languages.setLanguageConfiguration('toml', {
      comments: { lineComment: '#' },
      brackets: [['[', ']'], ['{', '}']],
      autoClosingPairs: [
        { open: '[', close: ']' }, { open: '{', close: '}' },
        { open: '"', close: '"' }, { open: "'", close: "'" },
      ],
    });
    monaco.languages.setMonarchTokensProvider('toml', {
      tokenizer: {
        root: [
          [/^\s*\[\[?[^\]]*\]\]?/, 'type'],
          [/#.*$/, 'comment'],
          [/[A-Za-z0-9_.-]+(?=\s*=)/, 'key'],
          [/"""/, 'string', '@mlstring'],
          [/"([^"\\]|\\.)*"/, 'string'],
          [/'[^']*'/, 'string'],
          [/\b(true|false)\b/, 'keyword'],
          [/[+-]?(0x[0-9A-Fa-f_]+|\d[\d_]*(\.\d+)?([eE][+-]?\d+)?)/, 'number'],
        ],
        mlstring: [[/"""/, 'string', '@pop'], [/./, 'string']],
      },
    });
  }

  // The colours come from the application (resources/themes/*.toml), never from this file:
  // `theme` is { base, inherit, rules, colors } as monaco.editor.defineTheme takes it, plus
  // `debug`: the colours of the debugger marks, which become CSS variables.
  const THEME = 'stmr';
  const DEBUG_VARIABLES = {
    breakpoint: '--ne-breakpoint',
    breakpoint_unverified: '--ne-breakpoint-unverified',
    execution_arrow: '--ne-execution-arrow',
    execution_line: '--ne-execution-line',
  };
  function applyTheme(theme) {
    const { debug, ...monacoTheme } = theme;
    monaco.editor.defineTheme(THEME, monacoTheme);
    monaco.editor.setTheme(THEME);
    for (const [key, variable] of Object.entries(DEBUG_VARIABLES)) {
      if (debug && debug[key]) document.documentElement.style.setProperty(variable, debug[key]);
    }
  }

  const DEBUG_STYLE = `
    .ne-breakpoint::before, .ne-execution-arrow::after {
      content: ''; position: absolute; left: 50%; top: 50%; box-sizing: border-box;
    }
    .ne-breakpoint::before {
      width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%;
      background: var(--ne-breakpoint);
    }
    .ne-breakpoint.ne-unverified::before {
      background: transparent; border: 2px solid var(--ne-breakpoint-unverified);
    }
    .ne-execution-arrow::after {
      width: 12px; height: 12px; margin: -6px 0 0 -6px; background: var(--ne-execution-arrow);
      clip-path: polygon(0 28%, 45% 28%, 45% 0, 100% 50%, 45% 100%, 45% 72%, 0 72%);
    }
    .ne-execution-line { background: var(--ne-execution-line); }
  `;
  function addDebugStyle() {
    const style = document.createElement('style');
    style.textContent = DEBUG_STYLE;
    document.head.appendChild(style);
  }

  function lineDecoration(model, line, options) {
    if (!Number.isInteger(line) || line < 1 || line > model.getLineCount()) return null;
    return {
      range: new monaco.Range(line, 1, line, 1),
      // The mark stays on its line while lines are inserted or removed around it.
      options: { stickiness: monaco.editor.TrackedRangeStickiness.NeverGrowsWhenTypingAtEdges,
        ...options },
    };
  }

  function drawBreakpoints(path) {
    const model = models.get(path);
    if (!model) return;
    const state = breakpoints.get(path) || { lines: [], verified: [] };
    const verified = new Set(state.verified);
    const decorations = state.lines.map((line) => lineDecoration(model, line, {
      glyphMarginClassName: verified.has(line) ? 'ne-breakpoint' : 'ne-breakpoint ne-unverified',
      zIndex: 10,
    })).filter(Boolean);
    breakpointIds.set(path, model.deltaDecorations(breakpointIds.get(path) || [], decorations));
  }

  function drawExecution(path) {
    const model = models.get(path);
    if (!model) return;
    const here = execution && execution.path === path;
    const decoration = here && lineDecoration(model, execution.line, {
      isWholeLine: true,
      className: 'ne-execution-line',
      glyphMarginClassName: 'ne-execution-arrow',
      zIndex: 20,
    });
    executionIds.set(path,
      model.deltaDecorations(executionIds.get(path) || [], decoration ? [decoration] : []));
  }

  // After an edit: the marks moved with their lines; tell Python where they are now, so the
  // breakpoints it keeps (and sends to the debugger) stay on the same code.
  function reportMovedBreakpoints(path) {
    const model = models.get(path);
    const ids = breakpointIds.get(path);
    const state = breakpoints.get(path);
    if (!model || !ids || !state) return;
    const lines = [...new Set(ids
      .map((id) => model.getDecorationRange(id))
      .filter(Boolean)
      .map((range) => range.startLineNumber))].sort((a, b) => a - b);
    const before = [...state.lines].sort((a, b) => a - b);
    if (lines.length === before.length && lines.every((line, i) => line === before[i])) return;
    breakpoints.set(path, { lines, verified: [] });  // moved code: not confirmed any more
    bridge.breakpointsMoved(path, lines);
  }

  // Before a model goes away: remember where its breakpoints moved to while it was edited.
  function keepBreakpoints(path) {
    const model = models.get(path);
    const ids = breakpointIds.get(path);
    breakpointIds.delete(path);
    executionIds.delete(path);
    if (!model || !ids) return;
    const lines = [], verified = [];
    for (const id of ids) {
      const range = model.getDecorationRange(id);
      const options = model.getDecorationOptions(id);
      if (!range || !options) continue;
      lines.push(range.startLineNumber);
      if (!/ne-unverified/.test(options.glyphMarginClassName || '')) {
        verified.push(range.startLineNumber);
      }
    }
    breakpoints.set(path, { lines, verified });
  }

  function addShortcuts(monaco) {
    const K = monaco.KeyMod, C = monaco.KeyCode;
    const isMac = /Mac/i.test(navigator.platform);
    const commands = [
      [K.CtrlCmd | C.KeyS, 'save'],
      [K.Shift | K.Alt | C.KeyF, 'format'],
      [K.CtrlCmd | K.Shift | C.KeyS, 'save_all'],
      [K.CtrlCmd | C.KeyB, 'verify'],
      [K.CtrlCmd | C.KeyU, 'upload'],
      [K.CtrlCmd | K.Shift | C.KeyM, 'serial_monitor'],
      [K.CtrlCmd | C.KeyP, 'quick_open'],
      [K.CtrlCmd | K.Shift | C.KeyF, 'project_search'],
      [K.CtrlCmd | K.Shift | C.KeyH, 'project_replace'],
      [K.CtrlCmd | C.KeyW, 'close_tab'],
      [K.CtrlCmd | C.KeyJ, 'toggle_bottom'],
      [K.CtrlCmd | C.Digit1, 'focus_tree'],
      [K.CtrlCmd | C.Equal, 'zoom_in'],
      [K.CtrlCmd | K.Shift | C.Equal, 'zoom_in'],
      [K.CtrlCmd | C.Minus, 'zoom_out'],
      [K.CtrlCmd | C.Digit0, 'zoom_reset'],
      // F8 jumps through cargo's problems in every file, not only Monaco's markers in this one.
      [C.F8, 'next_problem'],
      [K.Shift | C.F8, 'previous_problem'],
      [C.F5, 'debug_start'],
      [K.Shift | C.F5, 'debug_stop'],
      [K.CtrlCmd | K.Shift | C.F5, 'debug_restart'],
      [C.F6, 'debug_pause'],
      [C.F9, 'toggle_breakpoint'],
      [C.F10, 'step_over'],
      [C.F11, 'step_in'],
      [K.Shift | C.F11, 'step_out'],
      // Ctrl+Tab on every platform (WinCtrl is the Control key on macOS).
      [(isMac ? K.WinCtrl : K.CtrlCmd) | C.Tab, 'next_tab'],
      [(isMac ? K.WinCtrl : K.CtrlCmd) | K.Shift | C.Tab, 'previous_tab'],
    ];
    for (const [keys, name] of commands) {
      editor.addCommand(keys, () => {
        // A breakpoint from the keyboard goes the same way as a click in the gutter.
        if (name === 'toggle_breakpoint') {
          const position = editor.getPosition();
          if (activePath && position) bridge.breakpointToggled(activePath, position.lineNumber);
          return;
        }
        bridge.commandRequested(name);
      });
    }
  }

  function scrollNewDocumentToTop() {
    // A model shown while the widget was hidden (height 0) keeps a bogus scroll position.
    if (activePath && needsTop.has(activePath) && editor.getLayoutInfo().height > 0) {
      needsTop.delete(activePath);
      editor.setPosition({ lineNumber: 1, column: 1 });
      editor.setScrollPosition({ scrollTop: 0, scrollLeft: 0 });
    }
  }

  // A narrow editor needs its width for code more than for the minimap.
  function fitMinimap(width) {
    const enabled = minimapWanted && width >= MINIMAP_MIN_WIDTH;
    if (editor.getOption(monaco.editor.EditorOption.minimap).enabled !== enabled) {
      editor.updateOptions({ minimap: { enabled } });
    }
  }

  function setActive(path) {
    const model = models.get(path);
    if (!model || activePath === path) return;
    activePath = path;
    editor.setModel(model);
    scrollNewDocumentToTop();
  }

  // Beyond this many cells (lines before × lines after) the diff gives up and replaces the
  // changed middle as one block: 4M cells is a 16 MB table and well under a second.
  const MAX_DIFF_CELLS = 4000000;

  // A document as line units, each with its line break (the last one has none), so that
  // replacing whole units never has to think about where the document ends.
  function lineUnits(lines, eol) {
    return lines.map((line, i) => (i < lines.length - 1 ? line + eol : line));
  }

  // The blocks [i1, i2, j1, j2] where units a[i1..i2) became b[j1..j2): common lines at both
  // ends are skipped, the rest is a longest-common-subsequence diff.
  function diffUnits(a, b) {
    let start = 0;
    while (start < a.length && start < b.length && a[start] === b[start]) start++;
    let endA = a.length, endB = b.length;
    while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
    const n = endA - start, m = endB - start;
    if (n === 0 && m === 0) return [];
    if (n === 0 || m === 0 || n * m > MAX_DIFF_CELLS) return [[start, endA, start, endB]];
    const w = m + 1;
    const lcs = new Uint32Array((n + 1) * w);  // lcs[i*w+j]: of a[start+i..) and b[start+j..)
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        lcs[i * w + j] = a[start + i] === b[start + j]
          ? lcs[(i + 1) * w + j + 1] + 1
          : Math.max(lcs[(i + 1) * w + j], lcs[i * w + j + 1]);
      }
    }
    const blocks = [];
    let i = 0, j = 0, fromI = 0, fromJ = 0;
    while (i < n && j < m) {
      if (a[start + i] === b[start + j]) {
        if (fromI < i || fromJ < j) blocks.push([start + fromI, start + i, start + fromJ, start + j]);
        i++; j++; fromI = i; fromJ = j;
      } else if (lcs[(i + 1) * w + j] >= lcs[i * w + j + 1]) {
        i++;
      } else {
        j++;
      }
    }
    if (fromI < n || fromJ < m) blocks.push([start + fromI, endA, start + fromJ, endB]);
    return blocks;
  }

  // Edits that turn the model into `text` touching only the lines that differ: breakpoints,
  // folds and the cursor on the other lines stay with their code (rustfmt, a reload, a replace).
  function lineEdits(model, text) {
    const eol = model.getEOL();
    const lines = model.getLinesContent();
    const a = lineUnits(lines, eol);
    const b = lineUnits(text.split(/\r\n|\r|\n/), eol);
    const last = lines.length;
    const position = (unit) => (unit < last
      ? { lineNumber: unit + 1, column: 1 }
      : { lineNumber: last, column: lines[last - 1].length + 1 });
    return diffUnits(a, b).map(([i1, i2, j1, j2]) => {
      const from = position(i1), to = position(i2);
      return {
        range: new monaco.Range(from.lineNumber, from.column, to.lineNumber, to.column),
        text: b.slice(j1, j2).join(''),
      };
    });
  }

  window.stmr = {
    openDocument(path, text, language, revision) {
      let model = models.get(path);
      if (!model) {
        model = monaco.editor.createModel(text, language, monaco.Uri.file(path));
        model.neRevision = revision;
        model.neReplacing = false;
        model.onDidChangeContent((event) => {
          reportMovedBreakpoints(path);
          if (model.neReplacing) return;
          bridge.contentPatched(path, event.changes.map((change) => ({
            offset: change.rangeOffset, length: change.rangeLength, text: change.text,
          })), model.getVersionId(), model.neRevision);
        });
        models.set(path, model);
        needsTop.add(path);
        drawBreakpoints(path);
        drawExecution(path);
        // Monaco normalizes mixed line endings when creating a model. Synchronize once,
        // rather than sending the entire document on every keystroke.
        if (model.getValue() !== text) {
          bridge.documentReset(path, model.getValue(), model.getVersionId(), revision);
        }
      }
      setActive(path);
    },
    replaceText(path, text, revision, expectedText) {
      // Used after reloading a file from disk and after rustfmt; keeps undo history.
      const model = models.get(path);
      if (model) {
        if (revision !== undefined) model.neRevision = revision;
        if (expectedText !== undefined && model.getValue() !== expectedText) {
          bridge.documentReset(path, model.getValue(), model.getVersionId(), model.neRevision);
          return false;
        }
        model.neReplacing = true;
        try {
          if (model.getValue() !== text) {
            const expected = text.split(/\r\n|\r|\n/).join(model.getEOL());
            model.pushStackElement();
            model.pushEditOperations([], lineEdits(model, text), () => null);
            if (model.getValue() !== expected) {  // a diff mistake must never cost the text
              model.pushEditOperations([], [{ range: model.getFullModelRange(), text }], () => null);
            }
            model.pushStackElement();
          }
        } finally { model.neReplacing = false; }
        if (model.getValue() !== text) {
          bridge.documentReset(path, model.getValue(), model.getVersionId(), model.neRevision);
        }
        return true;
      }
      return false;
    },
    documentState(path) {
      const model = models.get(path);
      return model ? [model.getValue(), model.getVersionId(), model.neRevision] : null;
    },
    showDocument(path) { setActive(path); },
    closeDocument(path) {
      const model = models.get(path);
      if (!model) return;
      keepBreakpoints(path);
      models.delete(path);
      if (activePath === path) { activePath = null; editor.setModel(null); }
      model.dispose();
    },
    setMarkers(path, markers) {
      const model = models.get(path);
      if (!model) return;
      monaco.editor.setModelMarkers(model, 'cargo', markers.map((m) => ({
        severity: SEVERITY[m.level] || 2,
        message: m.message,
        code: m.code || undefined,
        startLineNumber: m.line,
        startColumn: m.column,
        endLineNumber: m.line,
        endColumn: model.getLineMaxColumn(Math.min(m.line, model.getLineCount())),
      })));
    },
    setBreakpoints(path, lines, verifiedLines) {
      breakpoints.set(path, { lines: lines.slice(), verified: verifiedLines.slice() });
      drawBreakpoints(path);
    },
    setExecutionLine(path, line) {
      const previous = execution && execution.path;
      execution = path && line ? { path, line } : null;
      if (previous) drawExecution(previous);
      if (path && path !== previous) drawExecution(path);
    },
    reveal(path, line, column) {
      setActive(path);
      needsTop.delete(path);
      const position = { lineNumber: line, column: column };
      editor.setPosition(position);
      editor.revealPositionInCenter(position);
      editor.focus();
    },
    setTheme(theme) { applyTheme(theme); },
    setFontSize(size) { editor.updateOptions({ fontSize: size }); },
    setBracketPairGuides(enabled) { editor.updateOptions({ guides: { bracketPairs: enabled } }); },
    setMinimap(enabled) {
      minimapWanted = enabled;
      fitMinimap(editor.getLayoutInfo().width);
    },
    focus() { editor.focus(); },
    trigger(actionId) {
      // Edit-menu actions (undo, find, ...) run inside Monaco.
      editor.focus();
      if (actionId === 'undo' || actionId === 'redo') {
        editor.trigger('menu', actionId, null);
        return;
      }
      const action = editor.getAction(actionId);
      if (action) action.run();
    },
  };

  // Workers cannot be started from file:// pages; Monaco then runs the editor worker
  // in the main thread, which is fine for firmware-sized files.
  self.MonacoEnvironment = { getWorker: () => { throw new Error('workers disabled'); } };

  new QWebChannel(qt.webChannelTransport, (channel) => {
    bridge = channel.objects.bridge;
    require.config({ paths: { vs: 'monaco/vs' } });
    // The theme is asked for before the editor exists, so it never shows in other colours.
    require(['vs/editor/editor.main'], () => bridge.initialTheme((theme) => {
      defineToml(monaco);
      addDebugStyle();
      applyTheme(JSON.parse(theme));
      editor = monaco.editor.create(document.getElementById('container'), {
        model: null,
        theme: THEME,
        automaticLayout: true,
        fontFamily: 'Menlo, "JetBrains Mono", Consolas, "DejaVu Sans Mono", monospace',
        fontSize: 13,
        minimap: { enabled: true },
        bracketPairColorization: { enabled: true },
        guides: { bracketPairs: false, indentation: true },
        renderWhitespace: 'selection',
        smoothScrolling: true,
        stickyScroll: { enabled: true },
        glyphMargin: true, // breakpoints and the debugger's current line
        tabSize: 4,
        insertSpaces: true,
        fixedOverflowWidgets: true,
        // Context menus in a shadow root cannot see the standalone Monaco theme styles.
        useShadowDOM: false,
      });
      editor.onDidChangeCursorPosition((e) => {
        bridge.cursorChanged(e.position.lineNumber, e.position.column);
      });
      // A click left of the code asks Python to toggle a breakpoint; nothing is drawn here.
      editor.onMouseDown((e) => {
        const T = monaco.editor.MouseTargetType;
        const t = e.target;
        if (!activePath || !t.position || !e.event.leftButton) return;
        if (t.type === T.GUTTER_GLYPH_MARGIN || t.type === T.GUTTER_LINE_NUMBERS) {
          bridge.breakpointToggled(activePath, t.position.lineNumber);
        }
      });
      editor.onDidLayoutChange(scrollNewDocumentToTop);
      editor.onDidLayoutChange((e) => fitMinimap(e.width));
      fitMinimap(editor.getLayoutInfo().width);
      addShortcuts(monaco);
      bridge.editorReady();
    }));
  });
})();
