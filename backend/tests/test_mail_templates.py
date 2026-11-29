"""Email templates: required fields, escaping, safe links, one-line subjects, the report footer."""
import pytest

from app.core.config import settings
from app.modules.mail.message import TemplateError
from app.modules.mail.templates import TEMPLATES, check_context, render

CONTEXTS = {
    "password_reset": {"name": "Meera Rao", "reset_url": "https://app.example.com/reset-password?token=abc&x=1", "expires_minutes": "30"},
    "password_changed": {"name": "Meera Rao"},
    "welcome": {"name": "Meera Rao", "app_url": "https://app.example.com/"},
    "welcome_verify": {"name": "Meera Rao", "verify_url": "https://app.example.com/verify-email?token=abc", "expires_hours": "48"},
    "email_verification": {"name": "Meera Rao", "verify_url": "https://app.example.com/verify-email?token=abc", "expires_hours": "48"},
    "critical_alert": {"title": "Battery is low", "body": "Battery is at 12%.", "app_url": "https://app.example.com/"},
    "notification": {"title": "Grid import is high", "body": "Import is 2.1 kW.", "app_url": "https://app.example.com/"},
    "support_request": {
        "reference": "VLT-7K3QX9", "name": "Meera Rao", "email": "meera@example.com", "topic": "Bills and tariff",
        "subject": "Bill looks high", "message": "My October bill is higher than expected.\nCan you check?", "account": "yes",
    },
    "support_ack": {"reference": "VLT-7K3QX9", "topic": "Bills and tariff", "reply_time": "within one business day"},
    "report": {
        "label": "Week 46", "kind": "weekly", "body_html": "<!doctype html><html><body><main><h1>Week 46</h1></main></body></html>",
        "body_text": "Week 46\nGeneration: 41 kWh", "unsubscribe_url": "https://api.example.com/auth/email/unsubscribe?token=t0k3n", "app_url": "https://app.example.com/",
    },
}


def test_every_template_has_a_sample_context_here():
    assert set(CONTEXTS) == set(TEMPLATES), "a new template needs a test context in this file"


@pytest.mark.parametrize("template", sorted(CONTEXTS))
def test_each_template_renders_a_subject_a_text_part_and_html(template):
    out = render(template, CONTEXTS[template])
    assert out.subject.strip() and "\n" not in out.subject
    assert len(out.text) > 20 and out.html.lstrip().lower().startswith("<!doctype html>")
    assert "<script" not in out.html.lower() and "http://" not in out.html.replace("http://www.w3.org", "")


@pytest.mark.parametrize("template", sorted(CONTEXTS))
def test_a_missing_field_is_named_and_refused(template):
    ctx = dict(CONTEXTS[template])
    dropped = TEMPLATES[template].required[0]
    del ctx[dropped]
    with pytest.raises(TemplateError, match=dropped):
        check_context(template, ctx)


def test_an_unknown_template_and_a_non_string_value_are_refused():
    with pytest.raises(TemplateError, match="unknown"):
        check_context("nope", {})
    with pytest.raises(TemplateError, match="strings"):
        check_context("password_changed", {"name": 5})


def test_the_reset_email_carries_the_link_in_both_parts_and_says_how_long_it_lasts():
    out = render("password_reset", CONTEXTS["password_reset"])
    link = CONTEXTS["password_reset"]["reset_url"]
    assert link in out.text and "30 minutes" in out.text and "Hi Meera," in out.text
    assert 'href="https://app.example.com/reset-password?token=abc&amp;x=1"' in out.html, "an ampersand in a link is escaped in HTML"


def test_hostile_values_are_escaped_in_html_and_cannot_add_headers():
    hostile = {"name": '<script>alert(1)</script>"', "reset_url": "https://app.example.com/r?t=1", "expires_minutes": "30"}
    out = render("password_reset", hostile)
    assert "<script>" not in out.html and "&lt;script&gt;" in out.html

    alert = render("critical_alert", {"title": "Low\r\nBcc: evil@example.com", "body": "<b>x</b>", "app_url": "https://app.example.com/"})
    assert "\n" not in alert.subject and "\r" not in alert.subject
    assert "<b>x</b>" not in alert.html and "&lt;b&gt;x&lt;/b&gt;" in alert.html


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,<script>1</script>", "ftp://example.com/x", "//example.com/x", "not a url", ""])
def test_a_link_that_is_not_http_or_https_is_refused(bad):
    with pytest.raises(TemplateError):
        render("welcome", {"name": "A", "app_url": bad})


def test_the_brand_comes_from_settings(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_BRAND_NAME", "Volta Home")
    out = render("welcome", CONTEXTS["welcome"])
    assert "Volta Home" in out.subject and "Volta Home" in out.html and "Volta Home" in out.text


def test_a_name_that_is_blank_falls_back_to_there():
    assert "Hi there," in render("password_reset", {**CONTEXTS["password_reset"], "name": "   "}).text


def test_a_critical_alert_subject_names_the_alert():
    assert render("critical_alert", CONTEXTS["critical_alert"]).subject == "[Suryaa alert] Battery is low"


# ------------------------------------------------------------------------------------------------------- reports


def test_the_report_keeps_its_page_adds_an_unsubscribe_footer_and_the_one_click_headers():
    out = render("report", CONTEXTS["report"])
    assert out.subject == "Your Suryaa weekly report: Week 46"
    assert out.html.index("Turn reports off") < out.html.index("</main>"), "the footer sits inside the report's card"
    assert "<h1>Week 46</h1>" in out.html
    assert "unsubscribe?token=t0k3n" in out.text and out.text.startswith("Week 46")
    assert out.headers == {
        "List-Unsubscribe": "<https://api.example.com/auth/email/unsubscribe?token=t0k3n>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


def test_the_report_body_is_trusted_but_everything_around_it_is_escaped():
    ctx = {**CONTEXTS["report"], "label": "<img src=x onerror=1>", "kind": "<b>"}
    out = render("report", ctx)
    assert "<img" not in out.html, "the label only goes into the subject, which is plain text"
    assert "<b>" not in out.html.split("</main>")[0].split("Turn reports off")[0].rsplit("You get this", 1)[-1], "the kind is escaped in the footer"
    assert "You get this &lt;b&gt; report" in out.html
    # The renderer that produced body_html escaped its own values; a body that was not an HTML page still gets the footer.
    bare = render("report", {**CONTEXTS["report"], "body_html": "<p>just text</p>"})
    assert bare.html.startswith("<p>just text</p>") and "Turn reports off" in bare.html


def test_the_report_unsubscribe_link_must_be_https_or_http():
    with pytest.raises(TemplateError):
        render("report", {**CONTEXTS["report"], "unsubscribe_url": "javascript:alert(1)"})


def test_only_report_and_rule_notifications_can_be_switched_off_by_the_user():
    optional = {name for name, spec in TEMPLATES.items() if spec.optional_for_user}
    assert optional == {"report", "notification"}, "account-security and critical-alert emails must always be sent"


def test_the_support_request_escapes_what_the_sender_typed_and_keeps_the_subject_on_one_line():
    hostile = dict(CONTEXTS["support_request"], subject="Help\r\nBcc: evil@example.com", message="<img src=x onerror=alert(1)>")
    out = render("support_request", hostile)
    assert "\n" not in out.subject and "\r" not in out.subject and out.subject.startswith("[Support VLT-7K3QX9]")
    assert "<img" not in out.html and "&lt;img" in out.html
    assert "meera@example.com" in out.text, "support replies to the address in the body"


def test_the_acknowledgement_repeats_only_the_reference_topic_and_reply_time():
    out = render("support_ack", CONTEXTS["support_ack"])
    assert "VLT-7K3QX9" in out.subject and "VLT-7K3QX9" in out.text
    assert "Bills and tariff" in out.text and "within one business day" in out.text
