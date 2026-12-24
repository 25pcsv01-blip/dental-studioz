"""Agent 2: every day finds who is due, writes the text, sends one per patient, books from the reply."""
from datetime import timedelta

AGENT = "recalls"


def run(c):
    due_before = (c.today() - timedelta(days=30 * c.cfg.RECALL_MONTHS)).isoformat()
    again_after = (c.today() - timedelta(days=30)).isoformat()
    due = c.q("SELECT * FROM patients p WHERE opted_out=0 AND last_visit IS NOT NULL AND last_visit<=? "
              "AND (last_recall IS NULL OR last_recall<=?) AND NOT EXISTS("
              "SELECT 1 FROM appointments a WHERE a.patient_id=p.id AND a.status='booked' AND a.start>=?)",
              due_before, again_after, c.today().isoformat())
    sent = 0
    for p in due:
        first = p["name"].split()[0]
        fallback = (f"Hi {first}, it's been a while since your last visit to {c.cfg.CLINIC_NAME}. "
                    "Time for a check-up?")
        text = c.llm.ask(
            f"Write a 2 sentence WhatsApp check-up reminder to {first} from {c.cfg.CLINIC_NAME}. "
            "No medical claims, no treatment details.", fallback, 150)
        if c.send(AGENT, p["phone"], f"{text}\nReply BOOK to pick a time, or STOP to opt out.", proactive=True):
            c.run("UPDATE patients SET last_recall=? WHERE id=?", c.today().isoformat(), p["id"])
            c.set_state(f"chat:{p['phone']}", {"source": "recall"})
            sent += 1
    c.log(AGENT, "daily check", f"{len(due)} due, {sent} messaged")
    return sent
