#!/usr/bin/env python3
"""Ask for the Meta WhatsApp values, save them in .env, go live and restart.
Run on the server:  sudo python3 deploy/connect_whatsapp.py
Secret values are typed hidden and are never printed."""
import getpass
import re
import secrets
import subprocess
import sys
from pathlib import Path


def update(text, values):
    for key, value in values.items():
        line = f"{key}={value}"
        text, n = re.subn(rf"(?m)^{key}=.*$", lambda _: line, text)
        if not n:
            text = text.rstrip("\n") + "\n" + line + "\n"
    return text


def current(text, key):
    m = re.search(rf"(?m)^{key}=(.*)$", text)
    return m.group(1).strip() if m else ""


def main(env=Path("/opt/clinic/.env")):
    text = env.read_text()
    print("Paste each value from your Meta app, then press Enter. Hidden values show nothing.\n")
    values = {
        "WHATSAPP_PHONE_ID": input("Phone number ID (WhatsApp > API Setup): ").strip(),
        "WHATSAPP_TOKEN": getpass.getpass("Access token (hidden): ").strip(),
        "WHATSAPP_APP_SECRET": getpass.getpass("App secret (App settings > Basic, hidden): ").strip(),
    }
    if not values["WHATSAPP_PHONE_ID"].isdigit() or not all(
            re.fullmatch(r"\S+", v) for v in values.values()):
        sys.exit("Nothing saved: a value is empty or wrong. The phone number ID has digits only.")
    values["WHATSAPP_VERIFY_TOKEN"] = current(text, "WHATSAPP_VERIFY_TOKEN") or secrets.token_hex(12)
    values["MODE"] = "live"
    env.write_text(update(text, values))  # rewriting keeps the file's owner and permissions
    subprocess.run(["systemctl", "restart", "clinic"], check=True)
    print("\nSaved. The system is now LIVE.")
    print("In Meta > WhatsApp > Configuration, enter:")
    print(f"  Callback URL: {current(text, 'PUBLIC_URL').rstrip('/')}/webhook/whatsapp")
    print(f"  Verify token: {values['WHATSAPP_VERIFY_TOKEN']}")
    print("Then subscribe to the 'messages' field.")


if __name__ == "__main__":
    main()
