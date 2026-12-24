"""Agent 5: asks every patient the next day, drafts replies; complaints come straight to you.

Everyone gets the same link. Asking only happy patients ("review gating") breaks Google's rules."""
AGENT = "reviews"


def run(c):
    rows = c.q("SELECT * FROM appointments WHERE status='completed' AND review_asked=0 "
               "AND substr(completed_at,1,10)<?", c.today().isoformat())
    n = 0
    for a in rows:
        p = c.patient(a["patient_id"])
        if c.send(AGENT, p["phone"], f"Hi {p['name'].split()[0]}, thank you for visiting "
                  f"{c.cfg.CLINIC_NAME}. How was it? {c.cfg.REVIEW_LINK}\n"
                  "Something wrong? Just reply here.", proactive=True):
            c.run("UPDATE appointments SET review_asked=1 WHERE id=?", a["id"])
            n += 1
    return n


def draft_reply(c, stars, review):
    stars = int(stars)
    fallback = ("Thank you for your kind words. We look forward to seeing you again." if stars >= 4 else
                "Thank you for telling us. We're sorry. Please contact the clinic so we can make it right.")
    text = c.llm.ask(
        f"Draft a public reply to this {stars}-star review. Do NOT confirm the reviewer is a patient "
        f"or mention any visit or treatment.\n<review>{review[:2000]}</review>", fallback, 200)
    title = "Review reply to post" if stars >= 4 else "COMPLAINT: low rating, check reply"
    return c.ask_approval(AGENT, "review_reply", title, text, {"stars": stars, "review": review[:2000]})
