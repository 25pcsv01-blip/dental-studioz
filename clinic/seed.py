"""Made-up sample data for demo mode. All phone numbers and emails are fictional."""
from datetime import timedelta

from .core import FMT


def seed(c):
    if c.one("SELECT 1 FROM patients"):
        return
    today = c.today()
    people = [("Asha Verma", 210, 12), ("Rohit Sharma", 60, 8), ("Meera Iyer", 250, 40),
              ("Kabir Khan", 120, 10), ("Neha Gupta", 190, 25), ("Arjun Nair", 30, 15)]
    ids = []
    for i, (name, ago, travel) in enumerate(people, 1):
        ids.append(c.run("INSERT INTO patients(name,phone,email,last_visit,travel_min) VALUES(?,?,?,?,?)",
                         name, f"+91000000000{i}", f"{name.split()[0].lower()}@example.com",
                         (today - timedelta(ago)).isoformat(), travel))
    hour = min(max(c.now().hour + 1, c.cfg.OPEN_HOUR), c.cfg.CLOSE_HOUR - 1)
    for pid, day, h, chair in [(ids[1], today, hour, 1), (ids[5], today, hour, 2),
                               (ids[3], today + timedelta(1), 10, 1)]:
        start = f"{day.isoformat()}T{h:02d}:00"
        c.run("INSERT INTO appointments(patient_id,start,chair,source) VALUES(?,?,?,?)", pid, start, chair, "demo")
    for pid in (ids[2], ids[3]):
        c.run("INSERT INTO waitlist VALUES(?,?)", pid, c.now().strftime(FMT))
    for row in [("Gloves (box)", 12, 0.3, 4, 20), ("Masks (box)", 3, 0.2, 3, 10), ("Anaesthetic (vial)", 40, 0.5, 10, 50),
                ("RCT file set", 20, 0.3, 6, 24), ("Gutta percha (pack)", 8, 0.1, 3, 10)]:
        c.run("INSERT INTO stock VALUES(?,?,?,?,?,?)", *row, "supplier@example.com")
    for offset in range(1, 8):
        for role in ("Dentist", "Assistant", "Front desk"):
            c.run("INSERT INTO shifts VALUES(?,?,?)", (today + timedelta(offset)).isoformat(), role,
                  "" if (offset == 3 and role == "Assistant") else f"{role} team")
    c.log("manager", "seeded", "demo data added")
