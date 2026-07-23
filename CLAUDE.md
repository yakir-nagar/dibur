# Dibur (דיבור) — Local Hebrew/English Dictation for macOS

Free, open-source (MIT), fully-local dictation: global Right-Option hotkey →
speak → whisper.cpp (Metal) → text pasted into the focused field. Hebrew UI
(RTL), code and comments in English. Published at github.com/yakirnagar/dibur.

## Architecture (one module each, in `app/`)

`main.py` orchestrator + state machine (idle→capturing→transcribing) ·
`hotkey.py` raw Quartz CGEventTap · `recorder.py` sounddevice capture ·
`transcriber.py` pywhispercpp wrapper · `paste.py` clipboard + Cmd+V injection
· `learning.py` personal vocabulary/fixes (learning.json) · `history.py`
SQLite+FTS5 · `postprocess.py` spoken punctuation · `ui.py` Qt window +
floating indicator · `tray.py` menu-bar item · `theme.py` design tokens+QSS ·
`glyphs.py` painted icons · `sounds.py` chimes · `config.py` defaults+paths.

Threading: Qt main thread; tap callback thread (sub-ms, never blocks — actions
queue to a worker thread); transcription worker thread. UI updates cross
threads only via queued signals. App data: `~/Library/Application Support/Dibur`.

## Hard-won macOS knowledge — do NOT rediscover or "simplify" away

- **pywhispercpp must be built from source** for Metal (PyPI wheels are
  CPU-only). CMake grabs the newest system python unless `Python_EXECUTABLE`
  points at the venv; the extension needs an `@loader_path` rpath or the
  bundled libggml dylibs aren't found. All encoded in `scripts/setup.sh`.
- **ggml-Metal asserts (SIGABRT) at process exit** if a whisper context is
  alive — `Transcriber` registers an atexit `unload()`; keep it.
- **pynput is banned**: its macOS listener converts CGEvents to NSEvents
  off-main-thread and SIGTRAPs on macOS 26 whenever the input source switches
  (Caps Lock He↔En). Hence the raw CGEventTap in `hotkey.py`.
- **The tap callback stalls the entire system keyboard while it runs.** It must
  return in microseconds: all real work goes through the action queue. A
  blocking call inside it (e.g. opening the mic while macOS shows the
  permission dialog) freezes the machine's keyboard.
- **The process must stay an accessory app** (`NSApplicationActivationPolicyAccessory`
  set at runtime — the launcher stub exec()s the venv python, losing the
  bundle's LSUIElement). The indicator window keeps
  `WindowTransparentForInput|WindowDoesNotAcceptFocus` and is force-floated via
  NSWindow level 25 + canJoinAllSpaces. Even so the process can end up
  frontmost — `paste.py` captures the target app at capture start and
  re-activates it before Cmd+V.
- **App bundles need a Mach-O executable** — macOS 26 refuses script
  executables (error -10669); `make_app_bundle.sh` compiles a tiny C stub.
- **Qt scroll areas default to an opaque light viewport** — the QSS forces
  them transparent, or dark-theme pages render white-on-white.
- Default hotkey is Right-Option because Ctrl+Space is the macOS input-source
  switcher on Hebrew/English machines.
- venv is built with `--copies`, but the copied binary still links the exact
  versioned `Cellar/python@3.13/<ver>` framework path — **any brew operation
  that upgrades or autoremoves python@3.13 kills the venv** (dyld "Library
  missing" at launch). It happened live: `brew install gh` autoremoved
  python@3.13. Recovery: `brew install python@3.13` (marks it user-requested,
  autoremove-proof) then `rm -rf .venv && bash scripts/setup.sh`.

## Verification

`.venv/bin/python -m unittest discover tests` (31 tests) and
`check_setup.py` (staged E2E: model+Metal → mic → Hebrew transcription →
paste). Real end-to-end = dictate into TextEdit via the .app bundle.
macOS permission prompts require a human at the machine.

## Rules

- Never put venv, models, or caches in cloud-synced paths.
- Hebrew UI strings; keep BiDi isolation for Latin words inside Hebrew text.
- The window opens only on explicit request (long-press Right-Option) — never
  uninvited.
