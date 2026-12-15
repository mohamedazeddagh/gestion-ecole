import os
import shutil
import socket
import subprocess
from pathlib import Path

import uvicorn

BASE = Path(__file__).resolve().parent


def start_whatsapp_service():
    """Start the local Baileys WhatsApp service (port 8011) if Node is present.

    WhatsApp direct sending is optional: without Node.js the app still runs
    and the WhatsApp buttons fall back to wa.me links.
    """
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", 8011)) == 0:
            return  # already running
    node = shutil.which("node")
    service = BASE / "whatsapp-service"
    if not node:
        print("Node.js introuvable : WhatsApp direct (Baileys) desactive. "
              "Installez Node.js LTS depuis nodejs.org, relancez l'installation, "
              "puis scannez le QR code dans Reglages > WhatsApp. "
              "Les boutons WhatsApp ouvrent le lien wa.me en attendant.")
        return
    if not (service / "node_modules").exists():
        print("Dependances WhatsApp non installees : lancez Installer-Ecole-Gestion.bat "
              "(npm install dans whatsapp-service). Lien wa.me utilise en attendant.")
        return
    log = open(service / "whatsapp.log", "ab")
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    subprocess.Popen([node, "server.js"], cwd=service, stdout=log,
                     stderr=subprocess.STDOUT, **kwargs)
    print("Service WhatsApp direct demarre sur http://127.0.0.1:8011")


if __name__ == "__main__":
    start_whatsapp_service()
    from app import config as app_config
    host = app_config.host()
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("ATTENTION: ECOLE_HOST=" + host + " expose l'application sur le reseau. "
              "Verifiez l'authentification et le pare-feu Windows.")
    uvicorn.run("app.main:app", host=host, port=app_config.port())
