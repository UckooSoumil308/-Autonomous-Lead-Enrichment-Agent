"""Install the locked project and Chromium with a project-local Python environment."""

import argparse
import os
import shutil
import subprocess
import sys

from run import PYTHON, ROOT, child_env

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


# Isolated mode deliberately ignores the launcher's source-path fallback.
IMPORT_CHECK = """
from pathlib import Path
import lead_enrichment.__main__
import lead_enrichment.checks
expected = Path('src/lead_enrichment/__init__.py').resolve()
if Path(lead_enrichment.__file__).resolve() != expected:
    raise ImportError("The installed agent points to another checkout")
"""

BROWSER_CHECK = """
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    try:
        page = browser.new_page()
        page.goto("data:text/html,<title>ready</title>")
        if page.title() != "ready":
            raise RuntimeError("Chromium did not render the test page")
    finally:
        browser.close()
"""


def verify_package(uv: str, env: dict[str, str]) -> None:
    for attempt in range(2):
        check = subprocess.run(
            [str(PYTHON), "-I", "-c", IMPORT_CHECK],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        if check.returncode == 0:
            print("Verified the CLI and provider checks.", flush=True)
            return
        if attempt == 0:
            print("Agent import failed. Reinstalling the local package...", flush=True)
            subprocess.run(
                [
                    uv,
                    "sync",
                    "--locked",
                    "--inexact",
                    "--python",
                    "3.12",
                    "--link-mode",
                    "copy",
                    "--reinstall-package",
                    "lead-enrichment-agent",
                ],
                cwd=ROOT,
                env=env,
                check=True,
            )
    raise RuntimeError(
        "Cannot import the agent after repair. Check the checkout and .venv.\n"
        + check.stderr.strip()
    )


def setup(with_deps: bool = False) -> None:
    if not (ROOT / "src/lead_enrichment/__init__.py").is_file():
        raise RuntimeError("Missing src/lead_enrichment. Restore the complete repository first.")
    env = child_env()
    if (ROOT / ".venv").exists():
        if not PYTHON.is_file() or subprocess.call(
            [str(PYTHON), "-I", "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 12))"],
            env=env,
        ):
            raise RuntimeError("Existing .venv needs Python 3.12. Move it aside before retrying.")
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
    verify_package(uv, env)
    print("Installing headless Chromium...", flush=True)
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(TOOLS / "browsers"))
    subprocess.run(
        [
            str(PYTHON),
            "-I",
            "-m",
            "playwright",
            "install",
            "chromium",
            "--only-shell",
            *(["--with-deps"] if with_deps else []),
        ],
        cwd=ROOT,
        env=env,
        check=True,
    )
    print("Checking Chromium with a local test page...", flush=True)
    try:
        subprocess.run(
            [str(PYTHON), "-I", "-c", BROWSER_CHECK], cwd=ROOT, env=env, check=True, timeout=45
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        hint = (
            " Run python3 setup_project.py --with-deps to install Linux libraries."
            if sys.platform.startswith("linux") and not with_deps
            else " Check browser permissions and the Playwright error above."
        )
        raise RuntimeError("Chromium failed the local page check." + hint) from exc
    create_config()
    command = "python" if os.name == "nt" else "python3"
    print(f"Setup complete. Configure .env, then run {command} run.py --check or {command} run.py.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-deps",
        action="store_true",
        help="Install Chromium system libraries on Linux (may require sudo)",
    )
    args = parser.parse_args()
    if args.with_deps and not sys.platform.startswith("linux"):
        parser.error("Use --with-deps only on Linux and Codespaces.")
    try:
        setup(args.with_deps)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
