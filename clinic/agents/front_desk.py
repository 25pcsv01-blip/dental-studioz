"""Agent 1: answers messages and calls day and night, finds a slot, books it, sends the details."""
import re
from datetime import date, datetime, timedelta

from ..core import FMT, clock, nice
from . import no_shows

AGENT = "front_desk"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
EMERGENCY = re.compile(r"bleed|unbearable|severe|swell|swollen|can'?t breathe|faint|unconscious|accident|"
                       r"emergency|broken jaw|khoon|bahut dard", re.I)
MEDICAL = re.compile(r"medicine|tablet|antibiotic|painkiller|dose|pain|hurt|fever|infection|dard|dawai|"
                     r"is it normal|should i take", re.I)


def parse_day(text, today):
    t = text.lower()
    if "day after tomorrow" in t:
        return today + timedelta(2)
    if re.search(r"\b(tomorrow|kal)\b", t):
        return today + timedelta(1)
    if re.search(r"\b(today|aaj)\b", t):
        return today
    for i, name in enumerate(DAYS):
        if re.search(rf"\b({name}|{name[:3]})\b", t):
            return today + timedelta((i - today.weekday()) % 7 or 7)
    m = re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", t)
    if m:
        parts = (int(m[1]), int(m[2]), int(m[3]))
    else:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", t)
        if not m:
            return None
        parts = (today.year, int(m[2]), int(m[1]))
    try:
        return date(*parts)
    except ValueError:
        return None


def parse_hour(text):
    m = re.search(r"\b(\d{1,2})(?::00)?\s*(am|pm)\b", text.lower()) or \
        re.search(r"\bat\s+(\d{1,2})(?::00)?\b()", text.lower())
    if not m:
        return None
    h, ap = int(m[1]), m[2]
    if not 0 <= h <= 23:
        return None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif not ap and h < 8:
        h += 12
    return h


def classify(c, text):
    t = text.lower().strip()
    rules = [("stop", r"^(stop|unsubscribe)\b"), ("waitlist", r"wait ?list"),
             ("cancel", r"\bcancel"), ("reschedule", r"resched|change.*(time|appointment)|postpone"),
             ("complaint", r"complain|worst|terrible|rude|refund|unhappy|overcharg"),
             ("hours", r"timing|hours|when.*open|address|location|where are you"),
             ("services", r"services|treatments|do you (do|offer|provide)|price|cost|charges|how much|fees?\b"),
             ("book", r"\b(book|rct|root canal|appointment|visit|come|slot|checkup|check-up|cleaning|tomorrow|today|kal)\b")]
    for name, pattern in rules:
        if re.search(pattern, t):
            return name
    if parse_day(t, c.today()):
        return "book"
    return c.llm.intent(text, ["book", "cancel", "reschedule", "complaint", "hours", "services", "medical", "other"])


def handle(c, phone, text, channel="whatsapp"):
    """Return the reply for one incoming message and do whatever it asks."""
    text = text.strip()[:1000]
    c.run("INSERT INTO messages(phone,direction,channel,body,ts,status) VALUES(?,?,?,?,?,?)",
          phone, "in", channel, text, c.now().strftime(FMT), "received")
    with c.lock:
        reply = _reply(c, phone, text)
    c.log(AGENT, "handled", f"{channel} from {phone}")
    return reply


def _reply(c, phone, text):
    p = c.one("SELECT * FROM patients WHERE phone=?", phone)
    key = f"chat:{phone}"
    st = c.get_state(key, {})

    if EMERGENCY.search(text):
        c.alert(AGENT, f"URGENT: call {p['name'] if p else phone} now", text)
        return ("This may be urgent. Please call 112 or go to the nearest hospital now. "
                "I have alerted our staff to call you.")

    if st.get("need_name"):
        name = re.sub(r"^(my name is|i am|i'm|this is)\s+", "", text, flags=re.I).strip()[:60]
        if not re.fullmatch(r"[^\d\n]{2,60}", name):
            return "Sorry, may I have your name?"
        c.run("INSERT INTO patients(name,phone) VALUES(?,?)", name, phone)
        first = st["first_message"]
        c.set_state(key, None)
        return _reply(c, phone, first)

    low = text.lower().strip(" .!")
    low = {"one": "1", "two": "2", "three": "3"}.get(low, low)  # spoken on a phone call
    offer = p and c.one("SELECT * FROM offers WHERE patient_id=? AND status='open' ORDER BY id DESC", p["id"])
    if offer and low in ("yes", "y", "ok", "haan", "no", "n", "nahi"):
        return no_shows.answer_offer(c, offer, low in ("yes", "y", "ok", "haan"))

    if st.get("choices") and low in [str(i + 1) for i in range(len(st["choices"]))]:
        start = st["choices"][int(low) - 1]
        return _confirm(c, p, start, st.get("move"), st.get("source", "front_desk"), key)

    intent = classify(c, text)
    if MEDICAL.search(text) or intent == "medical":
        if intent not in ("book", "cancel", "reschedule"):
            c.alert(AGENT, f"Medical question from {p['name'] if p else phone}", text)
            return ("I can't give medical advice. I've asked our dentist's team to call you. "
                    "Reply BOOK to pick a time too.")
        c.alert(AGENT, f"{p['name'] if p else phone} mentioned a symptom while booking", text)

    if intent == "stop":
        if p:
            c.run("UPDATE patients SET opted_out=1 WHERE id=?", p["id"])
            c.run("DELETE FROM waitlist WHERE patient_id=?", p["id"])
        return "Done. You won't get reminders from us. You can still message us any time."
    if intent == "hours":
        off = f" Closed on {c.cfg.CLOSED_DAYS}." if c.cfg.CLOSED_DAYS else ""
        where = f" Address: {c.cfg.CLINIC_ADDRESS}." if c.cfg.CLINIC_ADDRESS else ""
        call = f" Phone: {c.cfg.CLINIC_PHONE}." if c.cfg.CLINIC_PHONE else ""
        return (f"{c.cfg.CLINIC_NAME} is open {clock(c.cfg.OPEN_HOUR)} to {clock(c.cfg.CLOSE_HOUR)}."
                f"{off}{where}{call} Reply BOOK for a slot.")
    if intent == "services":
        return (f"{c.cfg.CLINIC_NAME} offers: {c.cfg.SERVICES}. The cost depends on an examination, "
                "so our dentist will confirm it. Reply BOOK for a visit.")
    if intent == "complaint":
        c.alert(AGENT, f"Complaint from {p['name'] if p else phone}", text)
        return "I'm sorry about this. I've passed it to the clinic owner, who will contact you."
    if intent in ("book", "reschedule", "waitlist") and not p:
        c.set_state(key, {"need_name": True, "first_message": text})
        return f"Welcome to {c.cfg.CLINIC_NAME}! May I have your name?"
    if intent == "waitlist":
        c.run("INSERT OR REPLACE INTO waitlist VALUES(?,?)", p["id"], c.now().strftime(FMT))
        return "You're on the wait list. We'll message you if an earlier slot opens."

    upcoming = p and c.one("SELECT * FROM appointments WHERE patient_id=? AND status='booked' AND start>? "
                           "ORDER BY start", p["id"], c.now().strftime(FMT))
    if intent == "cancel":
        if not upcoming:
            return "I don't see an upcoming appointment for this number."
        c.run("UPDATE appointments SET status='cancelled' WHERE id=?", upcoming["id"])
        c.log(AGENT, "cancelled", f"appointment {upcoming['id']}")
        no_shows.offer_slot(c, upcoming["start"], upcoming["chair"])
        return f"Cancelled your appointment on {nice(upcoming['start'])}. Reply BOOK for a new time."
    if intent in ("book", "reschedule"):
        move = upcoming["id"] if intent == "reschedule" and upcoming else None
        source = st.get("source", "front_desk")
        day, hour = parse_day(text, c.today()), parse_hour(text)
        if day and hour is not None:
            start = datetime(day.year, day.month, day.day, hour).strftime(FMT)
            if start > c.now().strftime(FMT) and start in c.slots(day) and c.free_chair(start):
                return _confirm(c, p, start, move, source, key)
        choices = c.open_slots(day or c.today())
        if not choices:
            c.alert(AGENT, f"No free slot for {p['name']}", text)
            return "We're full around then. Our staff will call you."
        c.set_state(key, {"choices": choices, "move": move, "source": source})
        options = "\n".join(f"{i}. {nice(s)}" for i, s in enumerate(choices, 1))
        return f"Here are the next free slots:\n{options}\nReply 1, 2 or 3."
    c.alert(AGENT, f"Message needs a person: {p['name'] if p else phone}", text)
    return "Thanks. Our team will reply soon. To book a visit, reply BOOK."


def _confirm(c, p, start, move, source, key):
    if not c.book(AGENT, p["id"], start, source):
        c.set_state(key, None)
        return "Sorry, that slot was just taken. Reply BOOK to see new times."
    if move:
        old = c.one("SELECT * FROM appointments WHERE id=?", move)
        c.run("UPDATE appointments SET status='cancelled' WHERE id=?", move)
        no_shows.offer_slot(c, old["start"], old["chair"])
    c.set_state(key, None)
    return f"Booked: {nice(start)} at {c.cfg.CLINIC_NAME}. Reply CANCEL if you can't make it."
