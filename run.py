#!/usr/bin/env python3
"""Start the clinic system:  python run.py   (add --fresh to reset demo data)"""
import secrets
import sys
import threading
import time

from clinic import manager
from clinic.config import ROOT, Config, load_env
from clinic.core import Clinic
from clinic.seed import seed
from clinic.server import serve


def main():
    load_env()
    cfg = Config()
    path = ROOT / ("clinic_live.db" if cfg.live else "clinic_demo.db")  # demo data never mixes with real
    if "--fresh" in sys.argv and not cfg.live:
        path.unlink(missing_ok=True)
    clinic = Clinic(cfg, path)
    if not cfg.live:
        seed(clinic)
    token = cfg.ADMIN_TOKEN or secrets.token_urlsafe(18)
    server = serve(clinic, token)

    def loop():
        while True:
            try:
                manager.tick(clinic)
            except Exception as exc:
                print("manager error:", exc)
            time.sleep(60)

    threading.Thread(target=loop, daemon=True).start()
    print(f"\n{cfg.CLINIC_NAME}: {'LIVE' if cfg.live else 'DEMO'} mode")
    print(f"Website:   http://127.0.0.1:{cfg.PORT}/")
    print(f"Dashboard: http://127.0.0.1:{cfg.PORT}/staff#{token}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
