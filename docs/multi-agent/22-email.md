# 22 — Email

Everything the product emails goes through one package, `backend/app/modules/mail/`, one queue and one worker. Tracker item: **4.7**
([13](./13-progress-tracker.md)). Settings are in `backend/.env.example` (section "Email").

## 1. What is sent, to whom, and when

| Template | Trigger | Recipient | User can switch it off | Sent by |
|---|---|---|---|---|
| `welcome_verify` | Password signup | The new account | No (one email, once) | `AuthService.signup` |
| `welcome` | First Google sign-in | The new account | No | `OAuthService` |
| `email_verification` | `POST /auth/email-verification/request`, or signup with `EMAIL_SEND_WELCOME=false` | The signed-in user | No | `AuthService` |
| `password_reset` | `POST /auth/password-reset/request` for an address with an account | That account | No | `AuthService` |
| `password_changed` | A password reset is confirmed | That account | No | `AuthService` |
| `critical_alert` | A critical notification is saved (low battery, grid outage, inverter fault) | The home's owner | No (safety) | `deliver.fan_out` |
| `notification` | A rule fires whose notify action says `"channel": "email"` | The rule's owner | By editing the rule | `EmailNotificationChannel` |
| `report` | The Reporter generated a weekly or monthly report | The home's owner | Yes: one-click link, or `PUT /auth/me/email-preferences` | `ReportEmailer` |

An unknown address on the reset form gets the same `204` and **no email**. A critical alert that comes from a rule is emailed once (by
the alert path), never twice.

## 2. How it fits together

```
 request / worker                         after the transaction commits                 mail worker (Celery, threads)
 ──────────────────                       ─────────────────────────────                 ─────────────────────────────
 AuthService / deliver / ReportEmailer ─► DeferredMailer ──(commit)──► CeleryMailer ──► RabbitMQ queue ──► send_email task
   mailer.send("password_reset", to,        keeps the email in the         checks the template      suryaa.notifications   │ render template
                name=..., reset_url=...)    session until COMMIT;          and the address, then                           │ provider.send()  Resend | SendGrid
                                            a rollback drops it            queues; never raises                            │ retry 30/60/120 s on 429, 5xx, timeout
                                                                                                                           └ permanent 4xx: give up, count "failed"
```

* **Why after the commit.** A reset token is a row in the request's transaction. Queueing first could email a link whose token a rollback
  then deletes. A rolled-back signup must not welcome a user who does not exist. Before this change the critical-alert email was queued
  before the commit; it now waits.
* **Why a queue.** A slow or failing provider never slows a request. A broker outage is a status (`failed`, counted) and never an
  exception in the caller.
* **Why render in the worker.** The queue message is a template name and a few strings. A template fix reaches messages already queued.
  `check_context` validates the fields when the email is queued, so a missing field is an error in the code that asked.
* **One worker process, threads.** Sending is network wait. One process keeps the Prometheus counters on one `/metrics` port.

## 3. Choosing a provider

The code supports **Resend** and **SendGrid** behind one method, `provider.send(message)`. Adding Amazon SES or another vendor is one
class and one branch in `resolved_provider_name`.

| | Resend | SendGrid (Twilio) |
|---|---|---|
| Fit | Fast to set up, simple API, built for developer-run products | The long-established choice at larger companies; subusers, IP pools, compliance paperwork |
| Pick it when | You want the shortest path to a working send | A customer or your security team asks for an established vendor, or you expect high volume and dedicated IPs |
| Idempotency on retry | `Idempotency-Key` header (sent) | Not offered; a worker crash mid-send can duplicate one email |
| Message tracking | Tags (`category`) | Categories and custom args (`message_id`) |

Amazon SES is the other very common enterprise choice (lowest cost at volume, region `ap-south-1` Mumbai for Indian users). It is not built
here. Prices and limits change: check each vendor's current page before you decide. **Recommendation:** start with **SendGrid** if
"enterprise" is the requirement, or **Resend** if you want to be sending today; switching later is a settings change.

### What you need to give me (either provider)

1. **The provider's API key**, created with **send-only** permission (SendGrid: "Mail Send" restricted access; Resend: "Sending access").
2. **A sending domain you own, verified with the provider.** The provider shows DNS records to add: SPF, DKIM (and add DMARC yourself).
   Until the domain is verified the provider rejects every message with a 403.
3. **The sender address** on that domain, for example `Suryaa <alerts@yourdomain.com>` (`EMAIL_FROM`), and optionally a reply-to (`EMAIL_REPLY_TO`).
4. **The two public addresses used in links**: `FRONTEND_URL` (where the reset and verify pages live) and `API_PUBLIC_URL` (serves the
   one-click unsubscribe). In production both must be public `https` addresses.
5. **Where to put the key:** `backend/.env` only (never committed, never pasted into a chat or a ticket):
   `EMAIL_PROVIDER=sendgrid` and `SENDGRID_API_KEY=...` (or `resend` and `RESEND_API_KEY=...`).

Then run, from `backend/`: `python -m app.modules.mail status` (shows what is set, never the key), and
`python -m app.modules.mail send-test --to you@yourdomain.com` (sends one real message without the queue). The deployment check
`python -m app.agents_platform.preflight` includes an "Email" row.

For development without a provider set `EMAIL_PROVIDER=console`: the worker writes each message to its log and sends nothing. The
recipient is masked and every link token is replaced by `[redacted]`, because a reset or verification token in a log is an account
takeover for anyone who reads it. To see working links on your own machine set `EMAIL_CONSOLE_SHOW_LINKS=true` (default false).
Production refuses the console provider (the preflight fails) and the API refuses to start with `EMAIL_CONSOLE_SHOW_LINKS=true`.

## 4. Security decisions

| Decision | Why |
|---|---|
| The reset token is no longer printed or logged. It goes only into the emailed link | The old stub printed it to the server log, which anyone with log access could use to take over an account |
| Tokens are stored as SHA-256 hashes; reset and verification tokens are single use and expire (30 minutes, 48 hours) | Same rule as refresh tokens |
| A password change sends `password_changed` | An unexpected reset is noticed |
| Templates escape every value, accept only `http`/`https` links, and fold subjects to one line | A name or title chosen by a user cannot inject markup, a `javascript:` link or a header |
| `EmailMessage` refuses a line break in the recipient, subject or a header | Header injection |
| Logs hold the template, the provider and a masked address (`m***@example.com`), never a subject, body or link | Links are credentials |
| The unsubscribe token is not a JWT: its own format, a key derived from the JWT secret with a different label | A token in an email must never work as an access token |
| `GET /auth/email/unsubscribe` only shows a confirmation page; the change is a `POST` (also the RFC 8058 one-click endpoint) | Mail scanners fetch links; a GET that unsubscribed would switch off reports for people who never clicked |
| Report emails carry `List-Unsubscribe` and `List-Unsubscribe-Post` headers | Mail apps show their own unsubscribe button |
| The address is not part of what a notification channel receives (`OutboundNotification` stays at seven fields) | The email channel looks the address up itself |
| The console provider is refused in production | It would print reset links to the log and deliver nothing |
| Deleting an account erases its verification tokens (listed in `agents_platform/erasure.py`) | The erasure guard test fails until every table with a user id is decided |

## 5. Operations

* **Run the worker:** `docker compose up -d email-worker` (the command is `celery -A app.modules.mail.tasks:celery_app worker -Q suryaa.notifications -P threads --concurrency=4`). The old command path
  `app.modules.assistant.notifications.tasks:celery_app` still starts the same worker. It is safe to scale: each message goes to one worker.
* **Metrics** (worker, `WORKER_METRICS_PORT`): `volta_email_deliveries_total{template, outcome}` with outcome `sent | skipped | retried | failed`.
  Alert on a rising `failed` count: it means rejected messages (usually an unverified domain or a revoked key) or retries used up.
* **Retries:** a timeout, `408`, `425`, `429` or `5xx` is retried after 30, 60, 120 seconds (`EMAIL_RETRY_BASE_SECONDS`, `EMAIL_MAX_RETRIES`), then counted `failed`. Any other `4xx` is final.
* **Delivery is at least once.** If the worker dies mid-send the message is delivered again. Resend absorbs that with an idempotency key; SendGrid can duplicate one email.
* **Reports:** the one-shot `reporter` job now needs the broker (compose `depends_on: rabbitmq`) because it queues the report emails.
* **Messages queued before this change** (task `suryaa.send_alert_email`) are still delivered: the task is kept.
* **Migration `202611210001`** adds `users.email_verified_at`, `users.email_reports_enabled` (default on) and `email_verification_tokens`. Existing Google users are marked verified;
  password users are not. Round-tripped (upgrade, backfill, downgrade, upgrade) on a scratch Postgres database.

## 6. Known limits (each has a tracker number)

| # | Limit | Planned in |
|---|---|---|
| 4.7a | **Bounces and complaints are not processed.** The provider tells us when an address bounces or marks us as spam through a webhook; none is wired, so a dead address keeps being emailed and reputation can suffer | follow-up |
| 4.7b | `home_notifications.email_status` ends at `queued`. `sent` and `failed` exist only in worker logs and metrics | follow-up |
| 4.7c | A report that was stored but whose email could not be queued is not retried by the job (the report exists, so the next run skips it) | follow-up |
| 4.7d | A user with several homes gets one report email per home with the same subject | follow-up |
| 4.7e | Verification is not enforced: an unverified address can log in and use everything. Whether to require it is a product decision | Y19 |
| 4.7f | The reset and verification tokens travel inside the queue message. Use TLS to the broker in production (`amqps://`); the tokens are short lived and single use | Y5-style deployment note |
| 4.7g | A rule set to email, when email is off, still delivers in the app only. The user is not told when approving the rule | follow-up |
| 4.7h | **No per-address throttle on password-reset requests.** The limit is per client address (`3/minute`), so one person can still fill someone's inbox from many addresses | follow-up |
| 4.7i | The links point at pages that do not exist yet: `FRONTEND_URL` + `/reset-password?token=` and `/verify-email?token=`. The frontend must read the token and call the two `confirm` endpoints | Y21 |
| 4.7j | **No real provider has been called.** Everything was tested with a mock transport and, end to end, with the console provider on a real Celery worker and RabbitMQ | Y20 |
| 4.7k | The worker has no health check in compose | follow-up |

## 7. Where things are

```
backend/app/modules/mail/
  message.py      EmailMessage, errors, address helpers      providers.py   Resend, SendGrid, console, provider choice
  templates.py    the eight templates (pure)                  mailer.py      MailPort, CeleryMailer, DeferredMailer
  tasks.py        Celery app, send_email, legacy alert task   sender.py      render + send
  links.py        reset / verify / app / unsubscribe links    unsubscribe.py signed one-click tokens
  __main__.py     python -m app.modules.mail status | send-test
backend/app/modules/assistant/notifications/email_channel.py   the rule "email" channel
backend/app/agents_platform/ambient/reporter/notify.py          the report emailer
backend/alembic/versions/202611210001_email_verification.py
tests: test_mail_providers, test_mail_templates, test_mail_tasks, test_account_emails, test_email_channel, test_report_email, test_mail_setup
```
