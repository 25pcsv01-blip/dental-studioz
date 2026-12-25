import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path=ROOT / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


DEFAULTS = {
    "CLINIC_NAME": "Dental Studioz", "CLINIC_ADDRESS": "", "CLINIC_PHONE": "", "CLOSED_DAYS": "",
    "SERVICES": "Dentures, dental implants, children's dentistry and general dental care", "CLINIC_TIMEZONE": "Asia/Kolkata", "CURRENCY": "₹",
    "OPEN_HOUR": "10", "CLOSE_HOUR": "22", "QUIET_START": "21", "QUIET_END": "9", "CHAIRS": "3", "RECALL_MONTHS": "6",
    "NOSHOW_MINUTES": "15", "UPI_ID": "", "REVIEW_LINK": "https://g.page/r/YOUR-CLINIC/review",
    "MODE": "demo", "ADMIN_TOKEN": "", "HOST": "127.0.0.1", "PORT": "8000",
    "ANTHROPIC_API_KEY": "", "CLAUDE_MODEL": "claude-haiku-5-5",
    "WHATSAPP_TOKEN": "", "WHATSAPP_PHONE_ID": "", "WHATSAPP_VERIFY_TOKEN": "",
    "WHATSAPP_APP_SECRET": "", "WHATSAPP_API_VERSION": "v23.0",
    "WHATSAPP_TEMPLATE": "", "WHATSAPP_TEMPLATE_LANG": "en",
    "TWILIO_AUTH_TOKEN": "", "PUBLIC_URL": "",
    "SMTP_HOST": "", "SMTP_PORT": "587", "SMTP_USER": "", "SMTP_PASSWORD": "", "SMTP_FROM": "",
    "SLACK_WEBHOOK_URL": "",
}


class Config:
    def __init__(self, **overrides):
        for key, default in DEFAULTS.items():
            setattr(self, key, str(overrides.get(key, os.environ.get(key, default))))
        for key in ("OPEN_HOUR", "CLOSE_HOUR", "CHAIRS", "RECALL_MONTHS", "NOSHOW_MINUTES", "PORT", "QUIET_START", "QUIET_END"):
            setattr(self, key, int(getattr(self, key)))

    @property
    def live(self):
        return self.MODE.lower() == "live"
