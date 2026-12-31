"""Launch the installed CLI without activating its environment."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main(args: list[str]) -> int:
    if not PYTHON.is_file():
        print("Run python setup_project.py first.", file=sys.stderr)
        return 1
    module = "lead_enrichment"
    if args[:1] == ["--check"]:
        module += ".checks"
        args = args[1:]
    try:
        return subprocess.call([str(PYTHON), "-m", module, *args], cwd=ROOT)
    except OSError as exc:
        print(f"Cannot start the agent: {exc}. Run python setup_project.py.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
