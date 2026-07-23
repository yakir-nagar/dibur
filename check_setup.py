"""Staged health check for the Dibur pipeline (run from the project root):

    .venv/bin/python check_setup.py [--no-paste]

Stages (a failure pinpoints the broken layer):
  1. imports + model file + engine load + Metal backend
  2. 4-second microphone capture (speak Hebrew!)
  3. transcription
  4. paste into TextEdit (skip with --no-paste)

Needs: Microphone permission (stage 2) and Accessibility (stage 4) for the
terminal running this script.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

SECONDS = 4


def fail(stage, message):
    print(f"\n❌ FAIL [{stage}]: {message}")
    sys.exit(1)


def ok(stage, message=""):
    print(f"✅ {stage}{': ' + message if message else ''}")


def main():
    with_paste = "--no-paste" not in sys.argv

    try:
        import numpy as np
        import sounddevice  # noqa: F401
        import pywhispercpp  # noqa: F401
        import pyperclip  # noqa: F401
        import Quartz  # noqa: F401
    except ImportError as e:
        fail("imports", f"{e} — run scripts/setup.sh")
    ok("imports")

    from config import load_config, model_path
    cfg = load_config()
    model_file = model_path(cfg)
    if not model_file.exists():
        fail("model", f"{model_file} missing — run scripts/download_model.sh")
    size = model_file.stat().st_size
    if size < 1_500_000_000:
        fail("model", f"only {size} bytes — download incomplete, re-run "
                      "scripts/download_model.sh")
    ok("model", f"{size / 1e9:.2f} GB")

    from transcriber import Transcriber
    engine = Transcriber(cfg)
    print("Loading the engine (about 10s the first time)...")
    started = time.monotonic()
    try:
        engine.load()
    except Exception as e:
        fail("engine", str(e))
    ok("engine", f"{time.monotonic() - started:.1f}s")

    if engine.metal_active:
        ok("Metal", "running on the GPU")
    elif engine.metal_active is None:
        print("⚠️  Metal state unknown (no whisper.log) — continuing")
    else:
        fail("Metal", "CPU-only build detected. Reinstall from source: "
             ".venv/bin/pip install --force-reinstall --no-cache-dir "
             "'pywhispercpp @ git+https://github.com/absadiki/pywhispercpp'")

    from recorder import Capture, default_input_exists, input_devices
    if not default_input_exists():
        fail("microphone", "no default input device. Grant Microphone access: "
             "System Settings → Privacy & Security → Microphone")
    print(f"Microphones: {[name for _, name in input_devices()]}")

    mic = Capture(cfg.get("input_device") or None)
    print(f"\n🎤 מקליט {SECONDS} שניות — דבר עברית עכשיו!")
    try:
        mic.begin()
    except Exception as e:
        fail("capture", f"stream failed: {e} — probably missing Microphone "
                        "permission for this terminal.")
    for i in range(SECONDS, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    audio = mic.finish()
    if audio.size < 16_000 * (SECONDS - 1):
        fail("capture", f"got only {audio.size} samples — permission or "
                        "device problem.")
    import numpy as np
    loudness = float(np.sqrt(np.mean(audio ** 2)))
    if loudness < 1e-4:
        fail("capture", "audio is pure silence — macOS may be feeding zeros "
                        "because Microphone permission is missing.")
    ok("capture", f"{audio.size} samples, rms={loudness:.4f}")

    print("Transcribing...")
    started = time.monotonic()
    try:
        text = engine.transcribe(audio)
    except Exception as e:
        fail("transcribe", str(e))
    if not text:
        fail("transcribe", "empty result — was anything actually said?")
    ok("transcribe", f"{time.monotonic() - started:.1f}s")
    print(f"\n📝 {text}\n")

    if with_paste:
        import subprocess
        from paste import paste_text
        print("Opening TextEdit; pasting in 2s (needs Accessibility)...")
        subprocess.run(["osascript",
                        "-e", 'tell application "TextEdit" to activate',
                        "-e", 'tell application "TextEdit" to make new document'],
                       check=False)
        time.sleep(2)
        paste_text(text, restore_clipboard=cfg.get("restore_clipboard", True))
        print("✅ paste sent — the text should be visible in TextEdit.")
        print("   (לא הופיע? הוסף את הטרמינל ל-Accessibility בהגדרות המערכת)")
    else:
        print("(paste stage skipped)")

    print("\n🎉 הכול תקין — דיבור מוכן.")


if __name__ == "__main__":
    main()
