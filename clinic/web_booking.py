"""Appointment requests from the public website. Nothing is booked until staff approve it,
because anyone can type any phone number into a web form."""
import re
import time
from datetime import date, datetime, timedelta

from .core import FMT, nice

AGENT = "front_desk"
SERVICES = ("General dental visit", "Dentures", "Dental implants", "Children's dentistry")
PER_HOUR_PER_VISITOR = 4
MAX_WAITING = 40
_recent = {}


def free_hours(c, day):
    d = date.fromisoformat(day)
    if not c.today() <= d <= c.today() + timedelta(29):
        return []
    now = c.now().strftime(FMT)
    return [int(s[11:13]) for s in c.slots(d) if s > now and c.free_chair(s)]


def request(c, data, visitor):
    if data.get("website"):  # hidden field that only bots fill
        return
    now = time.monotonic()
    hits = [t for t in _recent.get(visitor, []) if now - t < 3600]
    waiting = c.one("SELECT COUNT(*) FROM approvals WHERE kind='web_booking' AND status='pending'")[0]
    if len(hits) >= PER_HOUR_PER_VISITOR or waiting >= MAX_WAITING:
        raise ValueError("Too many requests just now. Please call the clinic.")
    name = " ".join(str(data.get("name", "")).split())[:60]
    digits = re.sub(r"\D", "", str(data.get("phone", "")))
    digits = digits[2:] if len(digits) == 12 and digits.startswith("91") else digits
    service = data.get("service")
    if len(name) < 2 or not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ValueError("Enter your name and a 10-digit mobile number.")
    if service not in SERVICES or not data.get("consent"):
        raise ValueError("Choose a treatment and agree to be contacted.")
    day, hour = str(data.get("date", "")), int(data.get("hour", -1))
    if hour not in free_hours(c, day):
        raise ValueError("That time is no longer free.")
    start = f"{day}T{hour:02d}:00"
    _recent[visitor] = hits + [now]
    c.ask_approval(AGENT, "web_booking", f"Web request: {name}, {nice(start)}",
                   f"Name: {name}\nMobile: +91{digits}\nTreatment: {service}\nTime: {nice(start)}\n"
                   "Call to check the number if unsure, then approve.",
                   {"name": name, "phone": f"+91{digits}", "start": start})


def confirm(c, payload):
    start = payload["start"]
    if datetime.strptime(start, FMT) <= c.now() or not c.free_chair(start):
        raise RuntimeError("that time has passed or is full: call the patient, then reject this request")
    p = c.one("SELECT * FROM patients WHERE phone=?", payload["phone"])
    pid = p["id"] if p else c.run("INSERT INTO patients(name,phone) VALUES(?,?)",
                                  payload["name"], payload["phone"])
    if not c.book(AGENT, pid, start, "website"):
        raise RuntimeError("could not book that time")
    c.send(AGENT, payload["phone"], f"Confirmed: {nice(start)} at {c.cfg.CLINIC_NAME}. "
                                    "Reply CANCEL if you can't make it.")
