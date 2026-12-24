"""What all agents share: clock, log, messaging, approvals and calendar."""
import json
import smtplib
import threading
import urllib.request
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from . import db as database
from .llm import Claude

FMT = "%Y-%m-%dT%H:%M"


class Clinic:
    def __init__(self, cfg, db_path, now=None):
        self.cfg = cfg
        self.db = database.connect(db_path)
        self.llm = Claude(cfg)
        self.fixed_now = now  # tests and demo set this
        self.lock = threading.RLock()

    # ---- time ----
    def now(self):
        if self.fixed_now:
            return self.fixed_now
        return datetime.now(ZoneInfo(self.cfg.CLINIC_TIMEZONE)).replace(tzinfo=None, second=0, microsecond=0)

    def today(self):
        return self.now().date()

    def quiet(self):
        return not self.cfg.QUIET_END <= self.now().hour < self.cfg.QUIET_START

    # ---- database helpers ----
    def q(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def one(self, sql, *args):
        rows = self.q(sql, *args)
        return rows[0] if rows else None

    def run(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).lastrowid

    def get_state(self, key, default=None):
        row = self.one("SELECT value FROM state WHERE key=?", key)
        return json.loads(row["value"]) if row else default

    def set_state(self, key, value):
        if value is None:
            self.run("DELETE FROM state WHERE key=?", key)
        else:
            self.run("INSERT OR REPLACE INTO state VALUES(?,?)", key, json.dumps(value))

    def log(self, agent, action, detail=""):
        self.run("INSERT INTO log(ts,agent,action,detail) VALUES(?,?,?,?)",
                 self.now().strftime(FMT), agent, action, detail)

    def patient(self, pid):
        return self.one("SELECT * FROM patients WHERE id=?", pid)

    # ---- messaging ----
    def send(self, agent, phone, text, proactive=False):
        """Send a WhatsApp message. Returns False if it was held back or failed."""
        p = self.one("SELECT * FROM patients WHERE phone=?", phone)
        if proactive and ((p and p["opted_out"]) or self.quiet()):
            return False
        status = "demo"
        if self.cfg.live:
            status = self._whatsapp(phone, text)
        self.run("INSERT INTO messages(phone,direction,channel,body,ts,status) VALUES(?,?,?,?,?,?)",
                 phone, "out", "whatsapp", text, self.now().strftime(FMT), status)
        self.log(agent, "message", f"to {phone}: {status}")
        return status in ("demo", "sent")

    def _whatsapp(self, phone, text):
        c = self.cfg
        if not (c.WHATSAPP_TOKEN and c.WHATSAPP_PHONE_ID):
            return "failed: WhatsApp not configured"
        since = (self.now() - timedelta(hours=24)).strftime(FMT)
        recent = self.one("SELECT 1 FROM messages WHERE phone=? AND direction='in' AND channel='whatsapp' "
                          "AND ts>=?", phone, since)
        body = {"messaging_product": "whatsapp", "to": phone.lstrip("+")}
        if recent:
            body |= {"type": "text", "text": {"body": text}}
        elif c.WHATSAPP_TEMPLATE:  # Meta only allows approved templates outside 24 hours
            body |= {"type": "template", "template": {
                "name": c.WHATSAPP_TEMPLATE, "language": {"code": c.WHATSAPP_TEMPLATE_LANG},
                "components": [{"type": "body", "parameters": [
                    {"type": "text", "text": " ".join(text.split())}]}]}}
        else:
            return "failed: outside 24h window and no WHATSAPP_TEMPLATE set"
        return self._post(f"https://graph.facebook.com/{c.WHATSAPP_API_VERSION}/{c.WHATSAPP_PHONE_ID}/messages",
                          body, {"Authorization": f"Bearer {c.WHATSAPP_TOKEN}"})

    def _post(self, url, body, headers=None):
        req = urllib.request.Request(url, json.dumps(body).encode(),
                                     {"content-type": "application/json", **(headers or {})})
        try:
            urllib.request.urlopen(req, timeout=15).close()
            return "sent"
        except Exception as exc:
            return f"failed: {exc}"

    def email(self, agent, to, subject, body):
        status = "demo"
        if self.cfg.live:
            c = self.cfg
            try:
                msg = EmailMessage()
                msg["From"], msg["To"], msg["Subject"] = c.SMTP_FROM or c.SMTP_USER, to, subject
                msg.set_content(body)
                with smtplib.SMTP(c.SMTP_HOST, int(c.SMTP_PORT), timeout=20) as s:
                    s.starttls()
                    s.login(c.SMTP_USER, c.SMTP_PASSWORD)
                    s.send_message(msg)
                status = "sent"
            except Exception as exc:
                status = f"failed: {exc}"
        self.run("INSERT INTO messages(phone,direction,channel,body,ts,status) VALUES(?,?,?,?,?,?)",
                 to, "out", "email", f"{subject}\n\n{body}", self.now().strftime(FMT), status)
        self.log(agent, "email", f"to {to}: {status}")
        return status in ("demo", "sent")

    # ---- things that need a human ----
    def alert(self, agent, title, body=""):
        return self.ask_approval(agent, "alert", title, body, {})

    def ask_approval(self, agent, kind, title, body, payload):
        aid = self.run("INSERT INTO approvals(kind,title,body,payload,created) VALUES(?,?,?,?,?)",
                       kind, title, body, json.dumps(payload), self.now().strftime(FMT))
        self.log(agent, "needs you", title)
        if self.cfg.live and self.cfg.SLACK_WEBHOOK_URL:  # title only: no patient details in chat
            self._post(self.cfg.SLACK_WEBHOOK_URL, {"text": f"Clinic needs you: {kind} #{aid}. Open the dashboard."})
        return aid

    # ---- calendar ----
    def slots(self, day: date):
        out = []
        if f"{day:%a}".lower() in [d.strip().lower()[:3] for d in self.cfg.CLOSED_DAYS.split(",")]:
            return out
        for hour in range(self.cfg.OPEN_HOUR, self.cfg.CLOSE_HOUR):
            out.append(datetime(day.year, day.month, day.day, hour).strftime(FMT))
        return out

    def free_chair(self, start):
        taken = {r["chair"] for r in self.q(
            "SELECT chair FROM appointments WHERE start=? AND status IN ('booked','arrived','completed')", start)}
        taken |= {r["chair"] for r in self.q(
            "SELECT chair FROM offers WHERE start=? AND status='open' AND expires>?",
            start, self.now().strftime(FMT))}
        return next((c for c in range(1, self.cfg.CHAIRS + 1) if c not in taken), None)

    def open_slots(self, first: date, limit=3, days=14):
        found, now = [], self.now().strftime(FMT)
        for offset in range(days):
            for s in self.slots(first + timedelta(offset)):
                if s > now and self.free_chair(s):
                    found.append(s)
                    if len(found) == limit:
                        return found
        return found

    def book(self, agent, pid, start, source, chair=None):
        with self.lock:
            if start <= self.now().strftime(FMT) and source != "waitlist":
                return None
            chair = chair or self.free_chair(start)
            if not chair or start not in self.slots(datetime.strptime(start, FMT).date()):
                return None
            aid = self.run("INSERT INTO appointments(patient_id,start,chair,source) VALUES(?,?,?,?)",
                           pid, start, chair, source)
            self.run("DELETE FROM waitlist WHERE patient_id=?", pid)
        self.log(agent, "booked", f"appointment {aid} at {start}, chair {chair}")
        return aid


def clock(hour):
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def nice(start):
    d = datetime.strptime(start, FMT)
    return f"{d:%a %d %b}, {d.hour % 12 or 12}:{d:%M} {d:%p}"
