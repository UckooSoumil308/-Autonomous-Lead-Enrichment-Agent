"""Install the locked project and Chromium with a project-local Python environment."""

import os
import shutil
import subprocess
import sys

from run import PYTHON, ROOT

TOOLS = ROOT / ".tools"


def find_uv() -> str:
    binary = "uv.exe" if os.name == "nt" else "uv"
    target = TOOLS / "bootstrap"
    for candidate in (TOOLS / "bin" / binary, target / "bin" / binary):
        if candidate.is_file():
            return str(candidate)
    installed = shutil.which("uv")
    if installed:
        return installed
    print("Installing uv in .tools (requires pip)...", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--target",
            str(target),
            "--no-deps",
            "--only-binary=:all:",
            "uv==0.14.0",
        ],
        check=True,
        cwd=ROOT,
    )
    return str(target / "bin" / binary)


def create_config() -> None:
    template = (ROOT / ".env.example").read_bytes()
    try:
        with (ROOT / ".env").open("xb") as config:
            config.write(template)
    except FileExistsError:
        print("Keeping existing .env.")


def setup() -> None:
    if (ROOT / ".venv").exists():
        if not PYTHON.is_file() or subprocess.call(
            [str(PYTHON), "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 12))"]
        ):
            raise RuntimeError("Existing .venv needs Python 3.12. Move it aside before retrying.")
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    env["UV_PROJECT_ENVIRONMENT"] = str(ROOT / ".venv")
    env["UV_PYTHON_INSTALL_DIR"] = str(TOOLS / "python")
    env["UV_CACHE_DIR"] = str(TOOLS / "cache")
    print("Setting up Python 3.12 and dependencies from uv.lock...", flush=True)
    uv = find_uv()
    if not PYTHON.is_file():
        # Use the standard CPython venv launcher on all platforms.
        subprocess.run(
            [
                uv,
                "run",
                "--no-project",
                "--python",
                "3.12",
                "python",
                "-m",
                "venv",
                "--without-pip",
                ".venv",
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )
    subprocess.run(
        [uv, "sync", "--locked", "--inexact", "--python", "3.12"],
        cwd=ROOT,
        env=env,
        check=True,
    )
    print("Installing headless Chromium...", flush=True)
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(TOOLS / "browsers"))
    subprocess.run(
        [str(PYTHON), "-m", "playwright", "install", "chromium", "--only-shell"],
        cwd=ROOT,
        env=env,
        check=True,
    )
    create_config()
    print("Setup complete. Configure .env, then run python run.py --check or python run.py.")


if __name__ == "__main__":
    try:
        setup()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
