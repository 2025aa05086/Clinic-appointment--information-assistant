"""Cross-platform launcher (Linux, macOS, Windows). Standard library only.

Usage: python start.py [port]        (default 8501, or $PORT)

1. creates .venv if missing, 2. installs missing or wrong-version packages from requirements.txt,
3. reports whether the app is already running or the port is busy, 4. otherwise starts Streamlit.
"""
import os
import re
import socket
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
IS_WINDOWS = os.name == "nt"
VENV_PY = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")

# Runs inside the venv interpreter; prints one line per missing or wrong-version package.
CHECK = r"""
from importlib import metadata
for line in open("requirements.txt"):
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    name, _, want = line.partition("==")
    try:
        have = metadata.version(name)
    except metadata.PackageNotFoundError:
        have = None
    if have != want:
        print(f"{name}=={want} (installed: {have or 'none'})")
"""


def say(msg):
    print(f"[start] {msg}", flush=True)


def ensure_venv():
    if VENV_PY.exists():
        out = subprocess.run([str(VENV_PY), "--version"], capture_output=True, text=True)
        say(f"Using existing virtual environment ({(out.stdout or out.stderr).strip()})")
        return
    say(f"No virtual environment found; creating .venv with Python {sys.version.split()[0]}")
    venv.EnvBuilder(with_pip=True).create(VENV)


def ensure_packages():
    out = subprocess.run([str(VENV_PY), "-c", CHECK], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"[start] Could not check packages:\n{out.stderr}")
    problems = [line for line in out.stdout.splitlines() if line.strip()]
    if not problems:
        say("All required packages are installed")
        return
    say("Packages to install or fix:")
    for line in problems:
        say(f"  - {line}")
    subprocess.run([str(VENV_PY), "-m", "pip", "install", "--quiet", "-r", "requirements.txt"],
                   cwd=ROOT, check=True)
    say("Packages installed")


def port_in_use(port):
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def listening_pid(port):
    """Best-effort PID of the process listening on the port, or None."""
    try:
        if IS_WINDOWS:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                                 text=True, timeout=10).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3] == "LISTENING" and parts[1].endswith(f":{port}"):
                    return int(parts[4])
        else:
            out = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"],
                                 capture_output=True, text=True, timeout=10).stdout.split()
            if out:
                return int(out[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def process_command(pid):
    try:
        if IS_WINDOWS:
            out = subprocess.run(["wmic", "process", "where", f"ProcessId={pid}", "get",
                                  "CommandLine,Name", "/value"], capture_output=True,
                                 text=True, timeout=10).stdout
            if not out.strip():  # wmic is removed on newer Windows; fall back to the image name
                out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                     capture_output=True, text=True, timeout=10).stdout
            return " ".join(out.split())
        return subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def report_ollama():
    """Informational only: the app works without Ollama (rules-only mode)."""
    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    model = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")
    try:
        import json
        import urllib.request
        with urllib.request.urlopen(f"{host}/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
        if any(n == model or n.split(":")[0] == model for n in names):
            say(f"Ollama is ready with {model}: enable the hybrid toggle in the sidebar")
        else:
            say(f"Ollama is running but {model} is not pulled: run  ollama pull {model}")
    except Exception:  # noqa: BLE001
        say("Ollama not detected: the app will run in rules-only mode (optional, see README)")


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8501))
    os.chdir(ROOT)
    ensure_venv()
    ensure_packages()
    report_ollama()

    if port_in_use(port):
        pid = listening_pid(port)
        cmd = process_command(pid) if pid else ""
        if re.search(r"streamlit", cmd, re.I):
            say(f"The app is already running on port {port} (PID {pid}): http://localhost:{port}")
        else:
            who = f" (PID {pid}: {cmd})" if pid and cmd else (f" (PID {pid})" if pid else "")
            say(f"Port {port} is busy{who}. Nothing was started.")
            say(f"Free it, or pick another port: python start.py {port + 1}")
        return 0

    say(f"Port {port} is free. Starting Streamlit at http://localhost:{port} (Ctrl+C to stop)")
    try:
        return subprocess.call([str(VENV_PY), "-m", "streamlit", "run", "app.py",
                                "--server.port", str(port), "--server.headless", "true"])
    except KeyboardInterrupt:
        say("Stopped")
        return 0


if __name__ == "__main__":
    sys.exit(main())
