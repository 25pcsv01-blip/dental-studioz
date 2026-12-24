"""Agent 6: sends the invoice after the visit, starts the claim, reminds until it is paid."""
from datetime import date
from urllib.parse import quote

AGENT = "payments"
REMIND_AFTER_DAYS = (3, 7, 14)


def pay_line(c, inv_id, amount):
    if not c.cfg.UPI_ID:
        return "You can pay at the front desk."
    return (f"Pay by UPI: upi://pay?pa={quote(c.cfg.UPI_ID)}&pn={quote(c.cfg.CLINIC_NAME)}"
            f"&am={amount:.2f}&cu=INR&tn=INV{inv_id}")


def invoice(c, appointment_id, amount, insurer=""):
    a = c.one("SELECT * FROM appointments WHERE id=?", appointment_id)
    if not a or a["status"] != "completed" or not 0 < float(amount) < 1e8:
        raise ValueError("invoice needs a completed visit and a positive amount")
    if c.one("SELECT 1 FROM invoices WHERE appointment_id=?", appointment_id):
        raise ValueError("this visit is already billed")
    p = c.patient(a["patient_id"])
    inv = c.run("INSERT INTO invoices(appointment_id,patient_id,amount,insurer,created) VALUES(?,?,?,?,?)",
                appointment_id, p["id"], float(amount), insurer, c.today().isoformat())
    if insurer:  # insurers have no common API: staff submits, agent tracks
        c.ask_approval(AGENT, "claim", f"Submit {insurer} claim for invoice {inv}",
                       f"Patient: {p['name']}\nAmount: {c.cfg.CURRENCY}{float(amount):,.0f}\nInsurer: {insurer}",
                       {"invoice_id": inv})
    else:
        c.send(AGENT, p["phone"], f"Invoice {inv}: {c.cfg.CURRENCY}{float(amount):,.0f} for your visit. "
                                  f"{pay_line(c, inv, float(amount))}")
    return inv


def mark_paid(c, invoice_id):
    c.run("UPDATE invoices SET status='paid' WHERE id=?", invoice_id)
    c.log(AGENT, "paid", f"invoice {invoice_id}")


def run(c):
    n = 0
    for i in c.q("SELECT * FROM invoices WHERE status='unpaid' AND insurer=''"):
        age = (c.today() - date.fromisoformat(i["created"])).days
        p = c.patient(i["patient_id"])
        if i["reminders"] < len(REMIND_AFTER_DAYS):
            if age >= REMIND_AFTER_DAYS[i["reminders"]] and c.send(
                    AGENT, p["phone"], f"Reminder: invoice {i['id']} of {c.cfg.CURRENCY}{i['amount']:,.0f} is "
                    f"unpaid. {pay_line(c, i['id'], i['amount'])}", proactive=True):
                c.run("UPDATE invoices SET reminders=reminders+1 WHERE id=?", i["id"])
                n += 1
        elif i["reminders"] == len(REMIND_AFTER_DAYS):
            c.alert(AGENT, f"Invoice {i['id']} still unpaid after 3 reminders", p["name"])
            c.run("UPDATE invoices SET reminders=reminders+1 WHERE id=?", i["id"])
    return n
