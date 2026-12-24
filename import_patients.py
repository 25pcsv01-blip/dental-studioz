#!/usr/bin/env python3
"""Load patients from patients.csv (or a file you name). Safe to run again: known numbers are skipped."""
import csv
import re
import sys
from datetime import datetime

from clinic.config import ROOT, Config, load_env
from clinic.core import Clinic


def phone_number(raw):
    """Turn an Indian number as usually typed into +91XXXXXXXXXX."""
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+"):
        return "+" + digits if 8 <= len(digits) <= 15 else None
    digits = digits[1:] if len(digits) == 11 and digits.startswith("0") else digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return "+91" + digits if len(digits) == 10 else None


def visit_date(raw):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def import_rows(c, rows):
    added, skipped = 0, []
    for line, row in enumerate(rows, 2):
        name = (row.get("name") or "").strip()
        phone = phone_number(row.get("phone") or "")
        seen = (row.get("last_visit") or "").strip()
        travel = (row.get("travel_minutes") or "").strip()
        if name == "Example Patient":
            continue
        if not name or not phone or (seen and not visit_date(seen)) or (travel and not travel.isdigit()):
            skipped.append(f"line {line}: check name, phone, date or travel minutes")
        elif c.one("SELECT 1 FROM patients WHERE phone=?", phone):
            skipped.append(f"line {line}: number already saved")
        else:
            c.run("INSERT INTO patients(name,phone,email,last_visit,travel_min) VALUES(?,?,?,?,?)",
                  name, phone, (row.get("email") or "").strip(), visit_date(seen), int(travel or 30))
            added += 1
    return added, skipped


def main():
    load_env()
    cfg = Config()
    clinic = Clinic(cfg, ROOT / ("clinic_live.db" if cfg.live else "clinic_demo.db"))
    source = sys.argv[1] if len(sys.argv) > 1 else ROOT / "patients.csv"
    with open(source, newline="", encoding="utf-8-sig") as f:
        added, skipped = import_rows(clinic, csv.DictReader(f))
    print(f"Added {added} patients ({'LIVE' if cfg.live else 'DEMO'} database).")
    print("\n".join(skipped))


if __name__ == "__main__":
    main()
