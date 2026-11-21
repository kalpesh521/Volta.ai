"""
Email: providers (Resend, SendGrid), templates, the queue and the Celery worker (docs/multi-agent/22-email.md).

    providers.py    Resend, SendGrid and a development console provider behind one `send(message)` method
    templates.py    password reset and change, welcome, address verification, critical alert, rule notification, report
    mailer.py       `MailPort`: queue now (`CeleryMailer`) or after the transaction commits (`DeferredMailer`)
    tasks.py        the Celery app and the `send_email` task (retries, metrics)
    sender.py       render + send, used by the task
    links.py        the links that go into emails
    unsubscribe.py  signed one-click unsubscribe tokens
    python -m app.modules.mail status | send-test --to you@example.com
"""
