"""Agent 7: tracks stock, reorders in time, logs sterilization, finds empty shifts."""
from datetime import timedelta

AGENT = "clinic_ops"
ROLES = ("Dentist", "Assistant", "Front desk")


def use_stock(c):
    """Called once per completed visit."""
    c.run("UPDATE stock SET qty=MAX(0, qty-per_visit)")


def log_sterilization(c, tool_set, staff):
    if not tool_set.strip() or not staff.strip():
        raise ValueError("tool set and staff name are required")
    c.run("INSERT INTO sterilization(tool_set,ts,staff) VALUES(?,?,?)",
          tool_set[:80], c.now().strftime("%Y-%m-%dT%H:%M"), staff[:60])
    c.log(AGENT, "sterilization", f"{tool_set} by {staff}")


def run(c):
    tomorrow = (c.today() + timedelta(1)).isoformat()
    visits = c.one("SELECT COUNT(*) n FROM appointments WHERE status='booked' AND substr(start,1,10)=?",
                   tomorrow)["n"]
    issues = []
    for s in c.q("SELECT * FROM stock"):
        if s["qty"] - visits * s["per_visit"] > s["reorder_at"]:
            continue
        issues.append(f"low: {s['item']}")
        if not c.get_state(f"order:{s['item']}"):
            body = (f"Hello,\n\nPlease supply {s['reorder_qty']:g} x {s['item']}.\n\n"
                    f"Thank you,\n{c.cfg.CLINIC_NAME}")
            c.ask_approval(AGENT, "order", f"Reorder {s['item']} ({s['qty']:g} left, {visits} visits tomorrow)",
                           body, {"item": s["item"], "to": s["supplier_email"]})
            c.set_state(f"order:{s['item']}", True)
    if not c.one("SELECT 1 FROM sterilization WHERE substr(ts,1,10)=?", c.today().isoformat()):
        issues.append("no sterilization logged today")
        c.alert(AGENT, "No sterilization logged today")
    for offset in range(1, 8):
        day = (c.today() + timedelta(offset)).isoformat()
        for role in ROLES:
            row = c.one("SELECT staff FROM shifts WHERE day=? AND role=?", day, role)
            key = f"shift:{day}:{role}"
            if row and not row["staff"] and not c.get_state(key):
                issues.append(f"empty shift {day} {role}")
                c.alert(AGENT, f"Empty shift: {role} on {day}")
                c.set_state(key, True)
    c.log(AGENT, "daily check", ", ".join(issues) or "all fine")
    return issues


def send_order(c, payload, body):
    if not c.email(AGENT, payload["to"], f"Order from {c.cfg.CLINIC_NAME}: {payload['item']}", body):
        raise RuntimeError("order email failed; check SMTP settings")


def received(c, item):
    s = c.one("SELECT * FROM stock WHERE item=?", item)
    if not s:
        raise ValueError("unknown item")
    c.run("UPDATE stock SET qty=qty+reorder_qty WHERE item=?", item)
    c.set_state(f"order:{item}", None)
    c.log(AGENT, "stock received", item)
