"""The manager: runs each agent on schedule, applies your decisions, writes the morning page."""
import json
from datetime import timedelta

from . import web_booking
from .agents import clinic_ops, no_shows, payments, recalls, reviews, treatment_plans

AGENT = "manager"
DAILY = [("recalls", 10, recalls.run), ("reviews", 11, reviews.run), ("payments", 12, payments.run),
         ("plans", 13, treatment_plans.run), ("clinic_ops", 16, clinic_ops.run)]


def tick(c):
    """Run every minute."""
    with c.lock:
        _safe(c, "no_shows", no_shows.run)
        for name, hour, job in DAILY:
            key = f"job:{name}"
            if c.now().hour >= hour and c.get_state(key) != c.today().isoformat():
                _safe(c, name, job)
                c.set_state(key, c.today().isoformat())
        if c.now().hour >= 8 and c.get_state("job:summary") != c.today().isoformat():
            c.set_state("job:summary", c.today().isoformat())
            page = summary(c)
            c.set_state("summary", page)
            if c.cfg.live and c.cfg.SLACK_WEBHOOK_URL:  # counts and totals only, no patient details
                c._post(c.cfg.SLACK_WEBHOOK_URL, {"text": "Morning summary: " + ", ".join(
                    f"{k.replace('_', ' ')}: {v}" for k, v in page.items())})


def _safe(c, name, job):
    try:
        job(c)
    except Exception as exc:  # one failing agent must not stop the rest
        c.log(name, "error", repr(exc))


def summary(c):
    today, yesterday = c.today().isoformat(), (c.today() - timedelta(1)).isoformat()

    def n(sql, *a):
        return c.one(sql, *a)[0] or 0

    return {
        "date": today,
        "booked_today": n("SELECT COUNT(*) FROM appointments WHERE substr(start,1,10)=? "
                          "AND status IN ('booked','arrived','completed')", today),
        "capacity": len(c.slots(c.today())) * c.cfg.CHAIRS,
        "no_shows_yesterday": n("SELECT COUNT(*) FROM appointments WHERE substr(start,1,10)=? "
                                "AND status='no_show'", yesterday),
        "billed_yesterday": n("SELECT SUM(amount) FROM invoices WHERE created=?", yesterday),
        "unpaid_total": n("SELECT SUM(amount) FROM invoices WHERE status='unpaid'"),
        "needs_you": n("SELECT COUNT(*) FROM approvals WHERE status='pending'"),
    }


def decide(c, approval_id, approve, edited=None):
    with c.lock:
        a = c.one("SELECT * FROM approvals WHERE id=? AND status='pending'", approval_id)
        if not a:
            raise ValueError("already decided or unknown")
        payload, body = json.loads(a["payload"]), edited or a["body"]
        if approve:  # act first: if sending fails it stays pending
            if a["kind"] == "quote":
                treatment_plans.send_quote(c, payload["plan_id"], body)
            elif a["kind"] == "order":
                clinic_ops.send_order(c, payload, body)
            elif a["kind"] == "web_booking":
                web_booking.confirm(c, payload)
        elif a["kind"] == "quote":
            c.run("UPDATE plans SET status='rejected' WHERE id=?", payload["plan_id"])
        elif a["kind"] == "order":
            c.set_state(f"order:{payload['item']}", None)
        status = "approved" if approve else "rejected"
        c.run("UPDATE approvals SET status=?, body=? WHERE id=?", status, body, approval_id)
        c.log(AGENT, status, a["title"])


def check_in(c, appointment_id):
    with c.lock:
        a = c.one("SELECT * FROM appointments WHERE id=?", appointment_id)
        if not a or a["status"] != "booked":
            raise ValueError("only a booked appointment can be checked in")
        c.run("UPDATE appointments SET status='arrived' WHERE id=?", appointment_id)


def complete(c, appointment_id, amount=0, insurer=""):
    with c.lock:
        a = c.one("SELECT * FROM appointments WHERE id=?", appointment_id)
        if not a or a["status"] != "arrived":
            raise ValueError("check the patient in first")
        if not 0 <= float(amount) < 1e8:
            raise ValueError("amount is not valid")
        c.run("UPDATE appointments SET status='completed', completed_at=? WHERE id=?",
              c.now().strftime("%Y-%m-%dT%H:%M"), appointment_id)
        c.run("UPDATE patients SET last_visit=? WHERE id=?", c.today().isoformat(), a["patient_id"])
        clinic_ops.use_stock(c)
        if float(amount) > 0:
            payments.invoice(c, appointment_id, amount, insurer)
