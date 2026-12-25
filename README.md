# Dental Studioz: Clinic AI Agents

Set up for 10 AM to 10 PM and 3 chairs. Settings are in `.env` (a hidden file on Mac/Linux).
It starts in demo mode.

Seven agents and a manager that run a clinic's admin, modelled on ReStructure AI's short
"How 7 AI Agents Keep a Clinic Fully Booked on Autopilot". This is an independent build, not their code.

## Start in 2 minutes (demo mode, nothing is sent)

1. Install Python 3.10 or newer.
2. Windows: double-click `start.bat`. Mac/Linux: `python3 run.py`
3. Open the full link printed in the terminal (it contains your password).

`python3 run.py --fresh` resets the sample data. Tests: `python3 -m unittest discover -s tests -t .`

## The website

`docs/index.html` is the public Dental Studioz website. The staff dashboard is at `/staff`.

- **Served by the clinic server:** visitors pick from free times. Each request waits under
  *Needs you* until staff approve it.
- **On static hosting such as GitHub Pages:** the form opens WhatsApp with the request filled in,
  to 9039369215, so that number must be on WhatsApp. It cannot see which times are free.

## Run it on a cloud server (stays on, with HTTPS)

You need an Ubuntu server (the smallest size from any provider is enough; pick an India
region) and a domain name.

1. At your domain provider, add an **A record** such as `clinic` pointing to the server's IP address.
2. Allow ports 22, 80 and 443 in the provider's firewall.
3. Copy the zip to the server: `scp clinic-agents.zip root@SERVER-IP:`
4. On the server:
   ```
   apt-get update && apt-get install -y unzip
   unzip clinic-agents.zip && cd clinic-agents
   sudo bash deploy/setup_server.sh clinic.yourdomain.com
   ```
5. Open the dashboard link it prints. It restarts by itself and backs up the live database daily.
   Backups stay on the same server, so copy them elsewhere too.

It starts in demo mode. To import patients after going live:
`cd /opt/clinic && sudo -u clinic python3 import_patients.py`

## Try each agent

| Agent | What to do on the dashboard | What happens |
|---|---|---|
| 1 Front Desk | Send "Can I come tomorrow?", then "1" | Offers slots, books one |
| 2 Recalls | Press **Run Recalls** (9 AM to 8 PM) | Messages patients due for a check-up |
| 3 No-Shows | Leave a booking unticked 15 min past its time, press **Run No-shows** | Offers the chair to the nearest wait-list patient; reply YES from their number |
| 4 Treatment Plans | Enter a plan and amount, approve under *Needs you* | Emails plan and quote, follows up after 2 days |
| 5 Reviews | Paste a review and press *Draft reply* | Draft waits for you; review requests go out the day after a visit |
| 6 Payments | **Arrived**, then **Visit done** with an amount | Invoice, UPI link, reminders on days 3, 7, 14, then tells you |
| 7 Clinic Ops | Press **Run Clinic ops** | Reorder drafts, empty shifts, missing sterilization log |

Sample patient numbers are `+910000000001` to `+910000000006`.

## The manager's timetable

No-shows and offers: every minute. Recalls 10:00, reviews 11:00, payments 12:00,
plan follow-ups 13:00, clinic ops 16:00, morning summary 08:00. The program must be running.

## Safety rules built in

- No medical advice. Emergency words send the caller to 112 and alert staff.
  This is keyword matching and can miss things: it is not triage.
- Treatment details are never put in chat messages the agents write.
- Quotes, supplier orders and claims wait for you. Review replies are drafts you post yourself.
- No unprompted messages from 9 PM to 9 AM. STOP opts a patient out.
- Every action is logged.

## Going live

Copy `.env.example` to `.env`, set `MODE=live` and a long `ADMIN_TOKEN`. Live mode uses a
separate, empty database (`clinic_live.db`).

- **Claude**: set `ANTHROPIC_API_KEY`. Patient messages the rules cannot read, plans and
  reviews are then sent to Anthropic's API.
- **WhatsApp**: use a number that is not on WhatsApp. Registering a number this way takes it out
  of the WhatsApp app. Then create a Meta developer app with WhatsApp. Fill the `WHATSAPP_*` values. Webhook:
  `https://YOUR-ADDRESS/webhook/whatsapp`, subscribe to `messages`. Proactive messages need an
  approved template with one body variable. Check the current Graph API version in Meta's docs.
- **Phone**: on a Twilio number set the voice webhook (POST) to `https://YOUR-ADDRESS/webhook/voice`,
  and set `TWILIO_AUTH_TOKEN` and `PUBLIC_URL`. Check that Twilio can give you a number that works
  in your country.
- **Email**: fill `SMTP_*` (for Gmail use an app password).
- **Slack**: `SLACK_WEBHOOK_URL` gets "needs you" pings and the morning summary.
- **Public address**: put the server behind HTTPS (a tunnel such as Cloudflare Tunnel, or a
  server with a reverse proxy).

## Before real patients

- Load your patients: copy `patients.example.csv` to `patients.csv`, fill it (keep the header row, delete the example), then run
  `python import_patients.py`. It goes into the live database only when `MODE=live`.
- Add your stock and shifts. They are rows in `clinic_live.db` (tables `stock`, `shifts`), editable with DB Browser for SQLite.
- Get patients' consent for WhatsApp messages and check your data protection duties
  (in India, the DPDP Act).
- Back up `clinic_live.db`. It is not encrypted, so protect the computer.
- One shared dashboard password; no separate staff logins.
- Slots are one hour. Set `CLOSED_DAYS` for your weekly off. Mark a patient **Arrived** on time,
  or they are treated as a no-show.

## Differences from the video

- Scheduling is built in, so n8n is not needed.
- Insurance claims are tracked, but you submit them: there is no common insurer API.
- Payment is confirmed by you (**Mark paid**), since a UPI link reports nothing back.
