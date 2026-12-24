"""Agent 4: explains the plan in plain words, asks you first, sends the quote, checks in 2 days later."""
from datetime import timedelta

from ..core import FMT

AGENT = "treatment_plans"


def create(c, patient_id, description, amount):
    p = c.patient(patient_id)
    if not p or not description.strip() or not 0 < float(amount) < 1e8:
        raise ValueError("need a patient, a description and a positive amount")
    explanation = c.llm.ask(
        "Rewrite this dentist's treatment plan in plain words for the patient. Do not add, remove "
        f"or recommend any treatment. Under 120 words.\n<plan>{description}</plan>",
        f"Your dentist has suggested the following:\n{description}\n"
        "Please ask us about anything that is not clear.")
    pid = c.run("INSERT INTO plans(patient_id,description,amount,explanation) VALUES(?,?,?,?)",
                patient_id, description, float(amount), explanation)
    body = (f"Dear {p['name']},\n\n{explanation}\n\nQuote: {c.cfg.CURRENCY}{float(amount):,.0f}\n\n"
            f"Reply to this message to go ahead or ask questions.\n{c.cfg.CLINIC_NAME}")
    c.ask_approval(AGENT, "quote", f"Approve quote for {p['name']}", body, {"plan_id": pid})
    return pid


def send_quote(c, plan_id, body):
    plan = c.one("SELECT * FROM plans WHERE id=?", plan_id)
    p = c.patient(plan["patient_id"])
    if not p["email"]:
        c.alert(AGENT, f"Hand {p['name']} the printed quote (no email on file)", body)
    elif not c.email(AGENT, p["email"], f"Your plan and quote from {c.cfg.CLINIC_NAME}", body):
        raise RuntimeError("quote email failed; check SMTP settings")
    else:  # no treatment details in chat
        c.send(AGENT, p["phone"], f"Hi {p['name'].split()[0]}, we've emailed your plan and quote.",
               proactive=True)
    c.run("UPDATE plans SET status='sent', sent_at=? WHERE id=?", c.now().strftime(FMT), plan_id)


def run(c):
    before = (c.now() - timedelta(days=2)).strftime(FMT)
    n = 0
    for plan in c.q("SELECT * FROM plans WHERE status='sent' AND sent_at<=?", before):
        p = c.patient(plan["patient_id"])
        if c.send(AGENT, p["phone"], f"Hi {p['name'].split()[0]}, any questions about the plan we sent? "
                                     "Reply BOOK when you'd like to start.", proactive=True):
            c.run("UPDATE plans SET status='followed_up' WHERE id=?", plan["id"])
            n += 1
    return n
