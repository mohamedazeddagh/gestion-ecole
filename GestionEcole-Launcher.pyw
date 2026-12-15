"""Desktop launcher for Gestion Ecole (run with pythonw, no terminal).

Starts the backend (port 8010) and the WhatsApp service (port 8011) if they
are down, waits for the backend health check, then opens the app in an
Edge/Chrome --app window. Use --background to only start the services
without opening a window. Use --watchdog (auto-start at Windows logon,
default in the installer) to keep running hidden and restart the backend
or WhatsApp service within ~30s if either dies, so the system stays up
24/7 while the PC is on. Only one watchdog runs at a time (lock port).
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
APP_URL = "http://127.0.0.1:8010"
HEALTH_URL = APP_URL + "/health"


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def healthy():
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def spawn(args, cwd, log_name):
    kwargs = {"cwd": str(cwd), "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    try:
        log = open(BASE / log_name, "ab")
        kwargs["stdout"] = log
        kwargs["stderr"] = subprocess.STDOUT
    except OSError:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    subprocess.Popen(args, **kwargs)


def pythonw():
    venv = BASE / ".venv" / "Scripts" / "pythonw.exe"
    if venv.exists():
        return str(venv)
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def start_backend():
    if healthy() or port_open(8010):
        return
    spawn([pythonw(), "run.py"], BASE, "ecole.log")


def start_whatsapp():
    # run.py also tries this; cover the case backend was already running.
    if port_open(8011):
        return
    node = shutil.which("node")
    service = BASE / "whatsapp-service"
    if node and (service / "node_modules").exists():
        spawn([node, "server.js"], service, "whatsapp-service/whatsapp.log")


def wait_healthy(timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if healthy():
            return True
        time.sleep(0.5)
    return healthy()


def find_browser():
    candidates = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        root = os.environ.get(env)
        if root:
            candidates += [
                Path(root) / "Microsoft/Edge/Application/msedge.exe",
                Path(root) / "Google/Chrome/Application/chrome.exe",
            ]
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def open_app():
    browser = find_browser()
    if browser:
        subprocess.Popen([browser, "--app=" + APP_URL, "--start-maximized"])
    else:
        webbrowser.open(APP_URL)


WATCHDOG_LOCK_PORT = 8012
WATCHDOG_INTERVAL = 30


def watchdog():
    """Keep backend + WhatsApp alive; restart whichever dies. Single instance."""
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", WATCHDOG_LOCK_PORT))
        lock.listen(1)
    except OSError:
        return  # another watchdog is already running
    while True:
        try:
            if not healthy():
                start_backend()
            start_whatsapp()  # no-op while port 8011 is listening
        except Exception:
            pass  # never let the watchdog itself die on a transient error
        time.sleep(WATCHDOG_INTERVAL)


def main():
    if "--watchdog" in sys.argv:
        start_backend()
        start_whatsapp()
        watchdog()
        return
    start_backend()
    start_whatsapp()
    wait_healthy()
    if "--background" not in sys.argv:
        open_app()


if __name__ == "__main__":
    main()
