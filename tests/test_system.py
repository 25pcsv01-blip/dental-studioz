import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from clinic import manager, web_booking
from clinic.agents import clinic_ops, front_desk, no_shows, payments, recalls, reviews, treatment_plans
from clinic.config import Config
from clinic.core import Clinic
from clinic.seed import seed
from clinic.server import meta_signature_ok, serve

ASHA, ROHIT, MEERA, KABIR, ARJUN = [f"+91000000000{i}" for i in (1, 2, 3, 4, 6)]


class Base(unittest.TestCase):
    def setUp(self):
        cfg = Config(MODE="demo", ANTHROPIC_API_KEY="", PORT="0", HOST="127.0.0.1", OPEN_HOUR="9",
                     CLOSE_HOUR="17", QUIET_START="20", CLOSED_DAYS="", CHAIRS="3", NOSHOW_MINUTES="15", RECALL_MONTHS="6", UPI_ID="clinic@upi")
        self.c = Clinic(cfg, ":memory:", now=datetime(2027, 1, 4, 9, 30))  # a Monday
        seed(self.c)

    def at(self, hour, minute=0, days=0):
        self.c.fixed_now = datetime(2027, 1, 4, hour, minute) + timedelta(days)

    def last_to(self, phone):
        return self.c.one("SELECT body FROM messages WHERE phone=? AND direction='out' ORDER BY id DESC", phone)[0]

    def count(self, sql, *a):
        return self.c.one(sql, *a)[0]


class Agents(Base):
    def test_front_desk_books_from_a_choice(self):
        self.assertIn("1.", front_desk.handle(self.c, ASHA, "Can I come tomorrow?"))
        self.assertIn("Booked", front_desk.handle(self.c, ASHA, "2"))

    def test_front_desk_books_exact_time_and_new_patient(self):
        self.assertIn("name", front_desk.handle(self.c, "+910000000099", "book tomorrow at 3pm"))
        self.assertIn("3:00 PM", front_desk.handle(self.c, "+910000000099", "Sana Ali"))

    def test_cancel_and_reschedule(self):
        self.assertIn("Cancelled", front_desk.handle(self.c, KABIR, "please cancel"))
        front_desk.handle(self.c, ROHIT, "reschedule to tomorrow at 2pm")
        self.assertEqual(self.count("SELECT COUNT(*) FROM appointments a JOIN patients p ON p.id=patient_id "
                                    "WHERE phone=? AND status='booked'", ROHIT), 1)

    def test_safety(self):
        self.assertIn("112", front_desk.handle(self.c, ASHA, "my gum is bleeding a lot"))
        self.assertIn("can't give medical advice", front_desk.handle(self.c, ASHA, "which tablet should i take?"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals WHERE kind='alert'"), 2)

    def test_full_slot_is_never_double_booked(self):
        for _ in range(3):
            self.c.book("t", 1, "2027-01-05T12:00", "t")
        self.assertIsNone(self.c.book("t", 2, "2027-01-05T12:00", "t"))

    def test_recalls_only_due_and_once(self):
        self.at(10)
        self.assertEqual(recalls.run(self.c), 3)  # Asha, Meera, Neha
        self.assertEqual(recalls.run(self.c), 0)
        front_desk.handle(self.c, ASHA, "BOOK")
        front_desk.handle(self.c, ASHA, "1")
        self.assertEqual(self.count("SELECT source FROM appointments ORDER BY id DESC"), "recall")

    def test_no_show_fills_from_waitlist_nearest_first(self):
        self.at(10, 16)  # Rohit and Arjun were due at 10:00
        self.assertEqual(no_shows.run(self.c), 2)
        self.assertIn("slot just opened", self.last_to(KABIR))  # 10 min away; Meera (40) is too far
        self.assertIn("It's yours", front_desk.handle(self.c, KABIR, "YES"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM appointments WHERE source='waitlist'"), 1)

    def test_unanswered_offer_expires(self):
        self.at(10, 16)
        no_shows.run(self.c)
        self.at(10, 27)
        no_shows.run(self.c)
        self.assertEqual(self.count("SELECT COUNT(*) FROM offers WHERE status='open'"), 0)

    def test_treatment_plan_waits_for_approval(self):
        treatment_plans.create(self.c, 1, "Root canal on tooth 26, then crown", 9000)
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 0)
        manager.decide(self.c, self.count("SELECT id FROM approvals"), True)
        self.assertNotIn("Root canal", self.last_to(ASHA))  # no treatment details in chat
        self.assertIn("Root canal", self.last_to("asha@example.com"))
        self.at(10, days=2)
        self.assertEqual(treatment_plans.run(self.c), 1)

    def test_visit_bill_reminders_review_and_stock(self):
        aid = self.count("SELECT id FROM appointments ORDER BY id")
        manager.check_in(self.c, aid)
        manager.complete(self.c, aid, 1500)
        self.assertIn("upi://pay", self.last_to(ROHIT))
        self.assertAlmostEqual(self.count("SELECT qty FROM stock WHERE item LIKE 'Gloves%'"), 11.7)
        self.at(11, days=1)
        self.assertEqual(reviews.run(self.c), 1)
        for day, sent in ((3, 1), (7, 1), (14, 1), (15, 0)):
            self.at(12, days=day)
            self.assertEqual(payments.run(self.c), sent)
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals WHERE title LIKE '%3 reminders%'"), 1)
        payments.mark_paid(self.c, 1)
        self.assertEqual(manager.summary(self.c)["unpaid_total"], 0)

    def test_review_reply_needs_approval(self):
        reviews.draft_reply(self.c, 1, "Waited an hour")
        self.assertIn("COMPLAINT", self.count("SELECT title FROM approvals"))

    def test_ops_reorders_once_and_emails_only_after_approval(self):
        self.at(16)
        issues = clinic_ops.run(self.c)
        self.assertIn("low: Masks (box)", issues)
        clinic_ops.run(self.c)
        orders = self.c.q("SELECT id FROM approvals WHERE kind='order'")
        self.assertEqual(len(orders), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 0)
        manager.decide(self.c, orders[0]["id"], True)
        self.assertEqual(self.count("SELECT channel FROM messages"), "email")

    def test_quiet_hours_and_opt_out(self):
        self.at(22)
        self.assertEqual(recalls.run(self.c), 0)
        self.at(10)
        front_desk.handle(self.c, ASHA, "STOP")
        self.assertEqual(recalls.run(self.c), 2)

    def test_manager_tick_runs_each_daily_job_once(self):
        self.at(17)
        manager.tick(self.c)
        before = self.count("SELECT COUNT(*) FROM messages")
        manager.tick(self.c)
        self.assertEqual(before, self.count("SELECT COUNT(*) FROM messages"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM log WHERE action='error'"), 0)


class DentalStudioz(unittest.TestCase):
    def setUp(self):
        cfg = Config(CLINIC_NAME="Dental Studioz", MODE="demo", ANTHROPIC_API_KEY="", OPEN_HOUR="10",
                     CLOSE_HOUR="21", CHAIRS="3", QUIET_START="21", QUIET_END="9", CLOSED_DAYS="Sunday")
        self.c = Clinic(cfg, ":memory:", now=datetime(2027, 1, 4, 9, 30))
        seed(self.c)

    def test_hours_chairs_and_closed_day(self):
        slots = self.c.slots(datetime(2027, 1, 4).date())
        self.assertEqual((slots[0][11:], slots[-1][11:], len(slots) * self.c.cfg.CHAIRS), ("10:00", "20:00", 33))
        self.assertEqual(self.c.slots(datetime(2027, 1, 10).date()), [])  # Sunday
        self.assertIsNone(self.c.book("t", 1, "2027-01-10T11:00", "t"))
        self.assertIn("10 AM to 9 PM", front_desk.handle(self.c, ASHA, "what are your timings?"))

    def test_root_canal_and_price_questions(self):
        self.assertIn("free slots", front_desk.handle(self.c, ASHA, "I need a root canal"))
        self.assertIn("Root canal", front_desk.handle(self.c, ASHA, "how much does RCT cost?"))

    def test_evening_no_show_is_still_handled(self):
        self.c.fixed_now = datetime(2027, 1, 4, 20, 30)
        self.assertFalse(self.c.quiet())


class WebsiteBooking(Base):
    def form(self, **change):
        return {"name": "Test Person", "phone": "98765 43210", "service": "Root canal treatment",
                "date": "2027-01-05", "hour": "11", "consent": "on", **change}

    def test_request_books_only_after_approval(self):
        web_booking.request(self.c, self.form(), "a")
        self.assertEqual(self.count("SELECT COUNT(*) FROM appointments WHERE source='website'"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 0)
        manager.decide(self.c, self.count("SELECT id FROM approvals"), True)
        self.assertIn("Confirmed", self.last_to("+919876543210"))

    def test_bad_and_repeated_requests_are_refused(self):
        for bad in ({"phone": "123"}, {"hour": "3"}, {"consent": ""}, {"date": "2030-01-01"}):
            with self.assertRaises(ValueError):
                web_booking.request(self.c, self.form(**bad), "b")
        web_booking.request(self.c, self.form(website="spam"), "b")
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals"), 0)
        for _ in range(4):
            web_booking.request(self.c, self.form(), "c")
        with self.assertRaises(ValueError):
            web_booking.request(self.c, self.form(), "c")


class Web(Base):
    def test_api_needs_token_and_webhooks_need_signature(self):
        server = serve(self.c, "secret")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def status(path, data=None, headers={}):
            try:
                with urllib.request.urlopen(urllib.request.Request(base + path, data, headers)) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code

        auth = {"Authorization": "Bearer secret"}
        msg = json.dumps({"phone": ASHA, "text": "book"}).encode()
        try:
            self.assertEqual(status("/"), 200)
            self.assertEqual(status("/staff"), 200)
            self.assertEqual(status("/api/public/slots?date=2027-01-05"), 200)
            self.assertEqual(status("/../.env"), 404)
            self.assertEqual(status("/api/state"), 401)
            self.assertEqual(status("/api/state", headers=auth), 200)
            self.assertEqual(status("/api/simulate", msg), 401)
            self.assertEqual(status("/api/simulate", msg, auth), 200)
            self.assertEqual(status("/api/complete", b'{"id": 999}', auth), 400)
            self.assertEqual(status("/webhook/whatsapp", b"{}"), 403)
            self.assertEqual(status("/webhook/voice", b"From=x"), 403)
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(meta_signature_ok("", b"x", "sha256=abc"))


if __name__ == "__main__":
    unittest.main()
