import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL, email TEXT DEFAULT '',
  last_visit TEXT, travel_min INTEGER DEFAULT 30, opted_out INTEGER DEFAULT 0, last_recall TEXT);
CREATE TABLE IF NOT EXISTS appointments(
  id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), start TEXT NOT NULL,
  chair INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'booked', source TEXT, completed_at TEXT,
  review_asked INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS one_per_chair ON appointments(start, chair)
  WHERE status IN ('booked','arrived','completed');
CREATE TABLE IF NOT EXISTS waitlist(patient_id INTEGER PRIMARY KEY, added TEXT);
CREATE TABLE IF NOT EXISTS offers(
  id INTEGER PRIMARY KEY, patient_id INTEGER, start TEXT, chair INTEGER,
  status TEXT DEFAULT 'open', expires TEXT);
CREATE TABLE IF NOT EXISTS plans(
  id INTEGER PRIMARY KEY, patient_id INTEGER, description TEXT, amount REAL,
  status TEXT DEFAULT 'awaiting_approval', explanation TEXT DEFAULT '', sent_at TEXT);
CREATE TABLE IF NOT EXISTS invoices(
  id INTEGER PRIMARY KEY, appointment_id INTEGER UNIQUE, patient_id INTEGER, amount REAL,
  insurer TEXT DEFAULT '', status TEXT DEFAULT 'unpaid', created TEXT, reminders INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS stock(
  item TEXT PRIMARY KEY, qty REAL, per_visit REAL, reorder_at REAL, reorder_qty REAL,
  supplier_email TEXT);
CREATE TABLE IF NOT EXISTS sterilization(id INTEGER PRIMARY KEY, tool_set TEXT, ts TEXT, staff TEXT);
CREATE TABLE IF NOT EXISTS shifts(day TEXT, role TEXT, staff TEXT DEFAULT '', PRIMARY KEY(day, role));
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY, kind TEXT, title TEXT, body TEXT, payload TEXT,
  status TEXT DEFAULT 'pending', created TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, phone TEXT, direction TEXT, channel TEXT, body TEXT, ts TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts TEXT, agent TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS seen(msg_id TEXT PRIMARY KEY);
"""


def connect(path):
    db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db
