"""Tiny helper launched with the base (non-venv) Python interpreter.

Qt/venv's launcher context breaks SAPI COM access; the base interpreter spawns
Windows PowerShell cleanly. Text is passed via WHALE_TTS_TEXT env (Unicode).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ps = shutil.which("powershell")
    if not ps:
        cand = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if cand.exists():
            ps = str(cand)
    if not ps:
        print("no powershell", file=sys.stderr)
        return 2
    script = Path(__file__).resolve().parent.parent / "assets" / "voice" / "sapi_synth.ps1"
    proc = subprocess.run(
        [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        env=os.environ,
        capture_output=True,
        timeout=22,
    )
    if proc.returncode != 0:
        try:
            sys.stderr.buffer.write(proc.stderr or b"")
        except Exception:
            pass
        return int(proc.returncode or 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
