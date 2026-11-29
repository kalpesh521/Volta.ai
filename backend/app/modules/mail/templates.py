"""
Email templates: pure functions from a small context of strings to a subject, a plain-text body and an HTML body.

* **Every value is escaped** before it reaches HTML (`html.escape`), so a name such as `<script>` shows up as text. The one
  exception is the report's `body_html`, which `agents_platform/ambient/reporter/render.py` has already escaped value by value.
* **Links must be http or https.** A `javascript:` or `data:` link raises `TemplateError`.
* **Subjects are one line.** Line breaks are folded into spaces, so a user-chosen name cannot add a header.
* The HTML uses inline styles and no images, scripts or external resources; the text part carries the same content and links.
* A template needs exactly the fields in `TEMPLATES[...].required`. A missing field raises `TemplateError` when the email is
  queued, in the caller's process, instead of failing later in the worker.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from html import escape
from urllib.parse import urlsplit

from app.core.config import settings
from app.modules.mail.message import TemplateError


@dataclass(frozen=True)
class Rendered:
    subject: str
    text: str
    html: str
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class TemplateSpec:
    required: tuple[str, ...]
    render: Callable[[Mapping[str, str]], Rendered]
    # Whether the user can switch this kind of email off. Account security and safety emails cannot be switched off.
    optional_for_user: bool = False


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _one_line(value: str, limit: int = 200) -> str:
    return " ".join(str(value).split())[:limit]


def _url(value: str, field_name: str) -> str:
    parts = urlsplit(str(value).strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise TemplateError(f"{field_name} must be an http or https link")
    return str(value).strip()


def _brand() -> str:
    return _one_line(settings.EMAIL_BRAND_NAME or "Suryaa", 60)


_BUTTON = (
    "display:inline-block;padding:12px 22px;border-radius:8px;background:#2B4BFF;color:#ffffff;"
    "text-decoration:none;font-weight:600"
)


def _page(*, preheader: str, heading: str, paragraphs: list[str], button: tuple[str, str] | None = None, footnote: str = "") -> str:
    """The shared frame. Every argument is already plain text; it is escaped here."""
    brand = _brand()
    body = "".join(f'<p style="margin:0 0 16px;line-height:1.55">{_e(p)}</p>' for p in paragraphs)
    cta = ""
    if button is not None:
        label, link = button
        cta = f'<p style="margin:24px 0"><a href="{_e(link)}" style="{_BUTTON}">{_e(label)}</a></p>'
        cta += (
            f'<p style="margin:0 0 16px;font-size:13px;color:#55657A;line-height:1.5">If the button does not work, copy this '
            f'link into your browser:<br><span style="word-break:break-all">{_e(link)}</span></p>'
        )
    note = f'<p style="margin:24px 0 0;font-size:13px;color:#55657A;line-height:1.5">{_e(footnote)}</p>' if footnote else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:24px 12px;background:#F3F6F9;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#0E1A2B">'
        f'<span style="display:none;max-height:0;overflow:hidden;opacity:0">{_e(preheader)}</span>'
        '<div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;padding:28px">'
        f'<p style="margin:0 0 20px;font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#2B4BFF">{_e(brand)}</p>'
        f'<h1 style="margin:0 0 16px;font-size:22px;line-height:1.25">{_e(heading)}</h1>'
        f"{body}{cta}{note}</div></body></html>"
    )


def _text(heading: str, paragraphs: list[str], button: tuple[str, str] | None = None, footnote: str = "") -> str:
    parts = [heading, ""]
    for paragraph in paragraphs:
        parts += [paragraph, ""]
    if button is not None:
        parts += [f"{button[0]}: {button[1]}", ""]
    if footnote:
        parts += [footnote, ""]
    parts.append(f"- {_brand()}")
    return "\n".join(parts)


def _first_name(ctx: Mapping[str, str]) -> str:
    return _one_line(ctx["name"], 100).split(" ")[0] or "there"


# --- account ----------------------------------------------------------------------------------------------------------


def _password_reset(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["reset_url"], "reset_url")
    minutes = _one_line(ctx["expires_minutes"], 10)
    heading = "Reset your password"
    paragraphs = [
        f"Hi {_first_name(ctx)}, we got a request to reset the password for your {_brand()} account.",
        f"This link works once and expires in {minutes} minutes.",
    ]
    foot = "If you did not ask for this, ignore this email. Your password stays the same."
    return Rendered(
        subject=f"Reset your {_brand()} password",
        text=_text(heading, paragraphs, ("Reset password", link), foot),
        html=_page(preheader="Your password reset link", heading=heading, paragraphs=paragraphs, button=("Reset password", link), footnote=foot),
    )


def _password_changed(ctx: Mapping[str, str]) -> Rendered:
    heading = "Your password was changed"
    paragraphs = [f"Hi {_first_name(ctx)}, the password for your {_brand()} account was just changed."]
    foot = "If this was not you, reset your password straight away and contact support."
    return Rendered(
        subject=f"Your {_brand()} password was changed",
        text=_text(heading, paragraphs, None, foot),
        html=_page(preheader="Password changed", heading=heading, paragraphs=paragraphs, footnote=foot),
    )


def _welcome(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["app_url"], "app_url")
    heading = f"Welcome to {_brand()}"
    paragraphs = [
        f"Hi {_first_name(ctx)}, your account is ready.",
        "Finish setting up your home and Suryaa can start watching your solar, battery and grid.",
    ]
    return Rendered(
        subject=f"Welcome to {_brand()}",
        text=_text(heading, paragraphs, ("Open the app", link)),
        html=_page(preheader="Your account is ready", heading=heading, paragraphs=paragraphs, button=("Open the app", link)),
    )


def _welcome_verify(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["verify_url"], "verify_url")
    hours = _one_line(ctx["expires_hours"], 10)
    heading = f"Welcome to {_brand()}"
    paragraphs = [
        f"Hi {_first_name(ctx)}, your account is ready. Please confirm this email address so we can reach you about your home.",
        f"The link works once and expires in {hours} hours.",
    ]
    foot = "If you did not create this account, ignore this email."
    return Rendered(
        subject=f"Welcome to {_brand()}: confirm your email",
        text=_text(heading, paragraphs, ("Confirm email", link), foot),
        html=_page(preheader="Confirm your email address", heading=heading, paragraphs=paragraphs, button=("Confirm email", link), footnote=foot),
    )


def _email_verification(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["verify_url"], "verify_url")
    hours = _one_line(ctx["expires_hours"], 10)
    heading = "Confirm your email address"
    paragraphs = [f"Hi {_first_name(ctx)}, confirm that this is your email address for {_brand()}.", f"The link works once and expires in {hours} hours."]
    foot = "If you did not ask for this, ignore this email."
    return Rendered(
        subject=f"Confirm your {_brand()} email",
        text=_text(heading, paragraphs, ("Confirm email", link), foot),
        html=_page(preheader="Confirm your email address", heading=heading, paragraphs=paragraphs, button=("Confirm email", link), footnote=foot),
    )


# --- alerts and rules -------------------------------------------------------------------------------------------------


def _critical_alert(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["app_url"], "app_url")
    title, body = _one_line(ctx["title"]), str(ctx["body"])[:1000]
    foot = "You get this email because it is a critical alert for your home."
    return Rendered(
        subject=f"[{_brand()} alert] {title}",
        text=_text(title, [body], ("Open the app", link), foot),
        html=_page(preheader=title, heading=title, paragraphs=[body], button=("Open the app", link), footnote=foot),
    )


def _notification(ctx: Mapping[str, str]) -> Rendered:
    link = _url(ctx["app_url"], "app_url")
    title, body = _one_line(ctx["title"]), str(ctx["body"])[:1000]
    foot = "You get this email because one of your automation rules is set to email you."
    return Rendered(
        subject=f"{_brand()}: {title}",
        text=_text(title, [body], ("Open the app", link), foot),
        html=_page(preheader=title, heading=title, paragraphs=[body], button=("Open the app", link), footnote=foot),
    )


# --- reports ----------------------------------------------------------------------------------------------------------


def _report(ctx: Mapping[str, str]) -> Rendered:
    """The stored report page with an unsubscribe footer added. `body_html` is already escaped by the report renderer."""
    unsubscribe = _url(ctx["unsubscribe_url"], "unsubscribe_url")
    app_url = _url(ctx["app_url"], "app_url")
    label, kind = _one_line(ctx["label"], 80), _one_line(ctx["kind"], 20)
    footer_html = (
        '<p style="margin:24px 0 0;font-size:12px;color:#5a6472;line-height:1.5">'
        f"You get this {_e(kind)} report because reports are on for your account. "
        f'<a href="{_e(unsubscribe)}">Turn reports off</a> or <a href="{_e(app_url)}">open the app</a>.</p>'
    )
    html = str(ctx["body_html"])
    for closing in ("</main>", "</body>"):
        index = html.rfind(closing)
        if index != -1:
            html = html[:index] + footer_html + html[index:]
            break
    else:
        html += footer_html
    text = (
        str(ctx["body_text"]).rstrip()
        + f"\n\nYou get this {kind} report because reports are on for your account. Turn them off: {unsubscribe}\n"
    )
    return Rendered(
        subject=f"Your {_brand()} {kind} report: {label}",
        text=text,
        html=html,
        headers={"List-Unsubscribe": f"<{unsubscribe}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
    )


# --- support (contact form) -------------------------------------------------------------------------------------------


def _support_request(ctx: Mapping[str, str]) -> Rendered:
    """To the support inbox. Everything the sender typed is escaped; the message keeps its line breaks in the text part."""
    reference, topic = _one_line(ctx["reference"], 20), _one_line(ctx["topic"], 60)
    name, email, subject = _one_line(ctx["name"], 100), _one_line(ctx["email"], 320), _one_line(ctx["subject"], 150)
    message = str(ctx["message"])[:5000]
    heading = f"{reference}: {subject}"
    paragraphs = [f"From: {name} <{email}>", f"Topic: {topic}", f"Signed in: {_one_line(ctx['account'], 60)}", message]
    foot = "Reply to the sender's address above. Do not reply to this email."
    return Rendered(
        subject=f"[Support {reference}] {topic}: {subject}",
        text=_text(heading, paragraphs, None, foot),
        html=_page(preheader=f"New support request from {name}", heading=heading, paragraphs=paragraphs, footnote=foot),
    )


def _support_ack(ctx: Mapping[str, str]) -> Rendered:
    """
    To the sender. It deliberately repeats nothing they typed (name, subject, message): anyone can enter any address in a
    public form, and echoing free text would let a stranger use this email to send their words to someone else.
    """
    reference, topic = _one_line(ctx["reference"], 20), _one_line(ctx["topic"], 60)
    reply = _one_line(ctx["reply_time"], 80)
    heading = "We got your message"
    paragraphs = [
        f"Thanks for contacting {_brand()} support. Your request about \u201c{topic}\u201d is logged as {reference}.",
        f"We usually reply {reply}. Mention {reference} if you write to us again about it.",
    ]
    foot = "If you did not contact us, ignore this email. Nothing else will be sent."
    return Rendered(
        subject=f"We got your message ({reference})",
        text=_text(heading, paragraphs, None, foot),
        html=_page(preheader=f"Request {reference} received", heading=heading, paragraphs=paragraphs, footnote=foot),
    )


TEMPLATES: dict[str, TemplateSpec] = {
    "password_reset": TemplateSpec(("name", "reset_url", "expires_minutes"), _password_reset),
    "password_changed": TemplateSpec(("name",), _password_changed),
    "welcome": TemplateSpec(("name", "app_url"), _welcome),
    "welcome_verify": TemplateSpec(("name", "verify_url", "expires_hours"), _welcome_verify),
    "email_verification": TemplateSpec(("name", "verify_url", "expires_hours"), _email_verification),
    "critical_alert": TemplateSpec(("title", "body", "app_url"), _critical_alert),
    "notification": TemplateSpec(("title", "body", "app_url"), _notification, optional_for_user=True),
    "support_request": TemplateSpec(("reference", "name", "email", "topic", "subject", "message", "account"), _support_request),
    "support_ack": TemplateSpec(("reference", "topic", "reply_time"), _support_ack),
    "report": TemplateSpec(("label", "kind", "body_html", "body_text", "unsubscribe_url", "app_url"), _report, optional_for_user=True),
}


def check_context(template: str, context: Mapping[str, str]) -> TemplateSpec:
    """Raise `TemplateError` unless the template exists and `context` has every field it needs, as strings."""
    spec = TEMPLATES.get(template)
    if spec is None:
        raise TemplateError(f"unknown email template {template!r}; use one of {sorted(TEMPLATES)}")
    missing = [key for key in spec.required if key not in context]
    if missing:
        raise TemplateError(f"template {template!r} needs {missing}")
    wrong = [key for key in spec.required if not isinstance(context[key], str)]
    if wrong:
        raise TemplateError(f"template {template!r}: {wrong} must be strings")
    return spec


def render(template: str, context: Mapping[str, str]) -> Rendered:
    return check_context(template, context).render(context)
