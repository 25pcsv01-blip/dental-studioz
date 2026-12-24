"""Public website, staff dashboard, its API, and the WhatsApp and phone webhooks (standard library only)."""
import base64
import hashlib
import hmac
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from xml.sax.saxutils import escape

from . import manager, web_booking
from .agents import clinic_ops, front_desk, payments, recalls, reviews, treatment_plans

PAGE = Path(__file__).with_name("dashboard.html")
WEBSITE = Path(__file__).resolve().parent.parent / "docs" / "index.html"


def state(c):
    rows = lambda sql, *a: [dict(r) for r in c.q(sql, *a)]
    return {
        "clinic": c.cfg.CLINIC_NAME, "currency": c.cfg.CURRENCY, "live": c.cfg.live,
        "now": c.now().strftime("%Y-%m-%d %H:%M"), "chairs": c.cfg.CHAIRS,
        "hours": list(range(c.cfg.OPEN_HOUR, c.cfg.CLOSE_HOUR)), "summary": manager.summary(c),
        "approvals": rows("SELECT * FROM approvals WHERE status='pending' ORDER BY id DESC"),
        "appointments": rows("SELECT a.*, p.name FROM appointments a JOIN patients p ON p.id=a.patient_id "
                             "WHERE substr(a.start,1,10)>=? AND a.status!='cancelled' ORDER BY a.start LIMIT 80",
                             c.today().isoformat()),
        "patients": rows("SELECT * FROM patients ORDER BY name"),
        "waitlist": rows("SELECT p.name, p.travel_min FROM waitlist w JOIN patients p ON p.id=w.patient_id"),
        "invoices": rows("SELECT i.*, p.name FROM invoices i JOIN patients p ON p.id=i.patient_id "
                         "ORDER BY i.id DESC LIMIT 30"),
        "stock": rows("SELECT * FROM stock"),
        "messages": rows("SELECT * FROM messages ORDER BY id DESC LIMIT 30"),
        "log": rows("SELECT * FROM log ORDER BY id DESC LIMIT 40"),
    }


def action(c, name, d):
    if name == "simulate":
        reply = front_desk.handle(c, d["phone"].strip(), d["text"], "simulator")
        if not c.cfg.live:  # show the reply on the dashboard; never message a real number from a test box
            c.send(front_desk.AGENT, d["phone"].strip(), reply)
        return {"reply": reply}
    if name == "decide":
        manager.decide(c, int(d["id"]), bool(d["approve"]), d.get("body"))
    elif name == "check_in":
        manager.check_in(c, int(d["id"]))
    elif name == "complete":
        manager.complete(c, int(d["id"]), float(d.get("amount") or 0), d.get("insurer", "").strip())
    elif name == "paid":
        payments.mark_paid(c, int(d["id"]))
    elif name == "plan":
        treatment_plans.create(c, int(d["patient_id"]), d["description"], float(d["amount"]))
    elif name == "review":
        reviews.draft_reply(c, d["stars"], d["review"])
    elif name == "sterilize":
        clinic_ops.log_sterilization(c, d["tool_set"], d["staff"])
    elif name == "received":
        clinic_ops.received(c, d["item"])
    elif name == "patient":
        phone = d["phone"].strip()
        if not (d["name"].strip() and phone.startswith("+") and phone[1:].isdigit()):
            raise ValueError("name, and phone like +9198..., are required")
        c.run("INSERT INTO patients(name,phone,email,last_visit,travel_min) VALUES(?,?,?,?,?)",
              d["name"].strip(), phone, d.get("email", "").strip(), d.get("last_visit") or None,
              int(d.get("travel_min") or 30))
    elif name == "run":
        jobs = {"recalls": recalls.run, "reviews": reviews.run, "payments": payments.run,
                "plans": treatment_plans.run, "clinic_ops": clinic_ops.run,
                "no_shows": manager.no_shows.run}
        return {"result": jobs[d["agent"]](c)}
    else:
        raise ValueError("unknown action")
    return {}


def meta_signature_ok(secret, body, header):
    want = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(want, header or "")


def twilio_signature_ok(token, url, params, header):
    data = url + "".join(k + params[k] for k in sorted(params))
    want = base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return bool(token) and hmac.compare_digest(want, header or "")


def make_handler(c, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else (
                body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def authed(self):
            given = self.headers.get("Authorization", "")
            return hmac.compare_digest(given.encode(), f"Bearer {token}".encode())

        def do_GET(self):
            url = urlsplit(self.path)
            q = dict(parse_qsl(url.query))
            if url.path == "/":
                return self.reply(200, WEBSITE.read_bytes(), "text/html")
            if url.path == "/staff":
                return self.reply(200, PAGE.read_bytes(), "text/html")
            if url.path == "/api/public/slots":
                try:
                    return self.reply(200, {"hours": web_booking.free_hours(c, q.get("date", ""))})
                except ValueError:
                    return self.reply(400, {"error": "bad date"})
            if url.path == "/webhook/whatsapp":
                verify = c.cfg.WHATSAPP_VERIFY_TOKEN
                if verify and q.get("hub.verify_token") == verify:
                    return self.reply(200, q.get("hub.challenge", ""), "text/plain")
                return self.reply(403, {"error": "bad verify token"})
            if url.path == "/api/state":
                return self.reply(200, state(c)) if self.authed() else self.reply(401, {"error": "token"})
            self.reply(404, {"error": "not found"})

        def do_POST(self):
            path = urlsplit(self.path).path
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= 200_000:
                return self.reply(413, {"error": "too large"})
            body = self.rfile.read(size)
            try:
                if path == "/webhook/whatsapp":
                    return self.whatsapp(body)
                if path == "/webhook/voice":
                    return self.voice(body)
                if path == "/api/public/book":
                    visitor = self.client_address[0]
                    if visitor == "127.0.0.1":  # behind our own HTTPS proxy
                        visitor = self.headers.get("X-Forwarded-For", visitor).split(",")[-1].strip()
                    with c.lock:
                        web_booking.request(c, json.loads(body or b"{}"), visitor)
                    return self.reply(200, {"ok": True})
                if path.startswith("/api/"):
                    if not self.authed():
                        return self.reply(401, {"error": "token"})
                    with c.lock:
                        return self.reply(200, action(c, path[5:], json.loads(body or b"{}")))
                self.reply(404, {"error": "not found"})
            except (ValueError, KeyError, RuntimeError, TypeError) as exc:
                self.reply(400, {"error": str(exc)})
            except Exception as exc:
                c.log("server", "error", repr(exc))
                self.reply(500, {"error": "server error"})

        def whatsapp(self, body):
            if not meta_signature_ok(c.cfg.WHATSAPP_APP_SECRET, body, self.headers.get("X-Hub-Signature-256")):
                return self.reply(403, {"error": "bad signature"})
            with c.lock:
                for entry in json.loads(body).get("entry", []):
                  for change in entry.get("changes", []):
                      for m in change.get("value", {}).get("messages", []):
                          if m.get("type") != "text" or c.one("SELECT 1 FROM seen WHERE msg_id=?", m["id"]):
                              continue
                          c.run("INSERT INTO seen VALUES(?)", m["id"])
                          phone = "+" + m["from"]
                          c.send(front_desk.AGENT, phone, front_desk.handle(c, phone, m["text"]["body"]))
            self.reply(200, {"ok": True})

        def voice(self, body):
            params = dict(parse_qsl(body.decode(), keep_blank_values=True))
            if not twilio_signature_ok(c.cfg.TWILIO_AUTH_TOKEN, c.cfg.PUBLIC_URL.rstrip("/") + self.path,
                                       params, self.headers.get("X-Twilio-Signature")):
                return self.reply(403, {"error": "bad signature"})
            heard = params.get("SpeechResult") or ""
            if not heard and params.get("Digits"):
                heard = params["Digits"]
            if heard:
                say = front_desk.handle(c, params.get("From", "unknown"), heard.strip(" ."), "phone")
                if say.startswith(("Booked", "It's yours")):  # text the details after the call
                    c.send(front_desk.AGENT, params.get("From", "unknown"), say)
                say = say.replace("Reply ", "Say ")
            else:
                say = f"Hello, this is {c.cfg.CLINIC_NAME}'s automated assistant. How can I help?"
            xml = (f'<?xml version="1.0" encoding="UTF-8"?><Response><Gather input="speech dtmf" numDigits="1" '
                   f'language="en-IN" speechTimeout="auto" action="/webhook/voice" method="POST">'
                   f'<Say language="en-IN">{escape(say)}</Say></Gather>'
                   f'<Say language="en-IN">Goodbye.</Say></Response>')
            self.reply(200, xml, "text/xml")

    return Handler


def serve(c, token):
    return ThreadingHTTPServer((c.cfg.HOST, c.cfg.PORT), make_handler(c, token))
