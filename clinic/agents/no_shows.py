"""Agent 3: spots a no-show, reaches out, opens the wait list and offers the chair to someone close."""
from datetime import datetime, timedelta

from ..core import FMT, nice

AGENT = "no_shows"
OFFER_MINUTES = 10
SLOT_MINUTES = 60


def run(c):
    now = c.now()
    # expired offers move on to the next person
    for o in c.q("SELECT * FROM offers WHERE status='open' AND expires<=?", now.strftime(FMT)):
        c.run("UPDATE offers SET status='expired' WHERE id=?", o["id"])
        offer_slot(c, o["start"], o["chair"])
    cutoff = (now - timedelta(minutes=c.cfg.NOSHOW_MINUTES)).strftime(FMT)
    late = c.q("SELECT * FROM appointments WHERE status='booked' AND start<=? AND start>=?",
               cutoff, c.today().isoformat())
    for a in late:
        c.run("UPDATE appointments SET status='no_show' WHERE id=?", a["id"])
        p = c.patient(a["patient_id"])
        c.log(AGENT, "no-show", f"appointment {a['id']}")
        c.send(AGENT, p["phone"], f"Hi {p['name'].split()[0]}, we missed you today. "
                                  "Reply BOOK to choose a new time.", proactive=True)
        offer_slot(c, a["start"], a["chair"])
    return len(late)


def candidates(c, start):
    """Wait-list patients who can arrive while the slot is still useful, nearest first."""
    minutes_left = (datetime.strptime(start, FMT) + timedelta(minutes=SLOT_MINUTES / 2)
                    - c.now()).total_seconds() / 60
    return c.q("SELECT p.* FROM waitlist w JOIN patients p ON p.id=w.patient_id "
               "WHERE p.opted_out=0 AND p.travel_min<=? "
               "AND p.id NOT IN (SELECT patient_id FROM offers WHERE start=?) "
               "AND p.id NOT IN (SELECT patient_id FROM offers WHERE status='open') "
               "AND p.id NOT IN (SELECT patient_id FROM appointments WHERE status='no_show' AND start=?) "
               "ORDER BY p.travel_min, w.added", minutes_left, start, start)


def offer_slot(c, start, chair):
    taken = c.one("SELECT 1 FROM appointments WHERE start=? AND chair=? AND status IN "
                  "('booked','arrived','completed')", start, chair)
    if taken or c.quiet():
        return None
    for p in candidates(c, start):
        expires = (c.now() + timedelta(minutes=OFFER_MINUTES)).strftime(FMT)
        oid = c.run("INSERT INTO offers(patient_id,start,chair,expires) VALUES(?,?,?,?)",
                    p["id"], start, chair, expires)
        if c.send(AGENT, p["phone"], f"Hi {p['name'].split()[0]}, a slot just opened: {nice(start)}. "
                                     f"Reply YES within {OFFER_MINUTES} minutes to take it, or NO.",
                  proactive=True):
            return oid
        c.run("UPDATE offers SET status='expired' WHERE id=?", oid)
    c.log(AGENT, "gap", f"nobody on the wait list for {start}")
    return None


def answer_offer(c, offer, accepted):
    if offer["expires"] <= c.now().strftime(FMT):
        c.run("UPDATE offers SET status='expired' WHERE id=?", offer["id"])
        offer_slot(c, offer["start"], offer["chair"])
        return "Sorry, that offer has expired. We'll keep you on the list."
    if not accepted:
        c.run("UPDATE offers SET status='declined' WHERE id=?", offer["id"])
        offer_slot(c, offer["start"], offer["chair"])
        return "No problem. You're still on the list."
    c.run("UPDATE offers SET status='taken' WHERE id=?", offer["id"])
    if c.book(AGENT, offer["patient_id"], offer["start"], "waitlist", offer["chair"]):
        return f"It's yours: {nice(offer['start'])}. See you soon!"
    return "Sorry, that slot is gone. We'll keep you on the list."
