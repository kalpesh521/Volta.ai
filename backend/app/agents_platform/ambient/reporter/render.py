"""
Report renderers: a self-contained HTML page and a plain-text version, both from the stored `ReportBody`.

HTML safety: every value that goes into the page, including numbers, dates, labels and the model-polished narrative, is
passed through `html.escape`. The template is a fixed string; nothing from the body is ever treated as markup, so text
such as `<script>` shows up as text. The page has no scripts, no external resources and no forms, and carries a
Content-Security-Policy meta tag; the API adds the same policy as a header and `X-Content-Type-Options: nosniff`.
"""
from __future__ import annotations

from html import escape

from app.agents_platform.ambient.reporter.models import ReportBody, bill_title

CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"

_STYLE = (
    "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;padding:24px 16px;background:#f6f7f9;color:#1b1f24}"
    "main{max-width:640px;margin:0 auto;background:#fff;border-radius:12px;padding:24px;box-shadow:0 1px 3px rgba(0,0,0,.08)}"
    "h1{font-size:1.4rem;margin:0 0 4px}h2{font-size:1.05rem;margin:24px 0 8px}p{line-height:1.5}"
    ".sub{color:#5a6472;margin:0 0 16px}table{width:100%;border-collapse:collapse}"
    "td,th{text-align:left;padding:6px 0;border-bottom:1px solid #e5e8ec}td.n,th.n{text-align:right}"
    ".warn{background:#fff6e5;border-left:4px solid #e0a100;padding:8px 12px;margin:8px 0;border-radius:4px}"
    "ul{padding-left:20px}li{margin:6px 0}small{color:#5a6472}"
    "@media (prefers-color-scheme:dark){body{background:#14171a;color:#e7eaee}main{background:#1d2126}"
    "td,th{border-color:#2d333a}.sub,small{color:#9aa4b0}.warn{background:#2b2412}}"
)


def e(value: object) -> str:
    return escape(str(value), quote=True)


def _fmt(value: float | None, unit: str = "") -> str:
    return "n/a" if value is None else f"{value:g}{unit}"


def _signed(value: float | None, unit: str) -> str:
    return "n/a" if value is None else f"{value:+g}{unit}"


def _rows(body: ReportBody) -> list[tuple[str, str]]:
    t = body.totals
    rows = [
        ("Solar generated", _fmt(t.generation_kwh, " kWh")),
        ("Home used", _fmt(t.consumption_kwh, " kWh")),
        ("Bought from grid", _fmt(t.import_kwh, " kWh")),
        ("Sent to grid", _fmt(t.export_kwh, " kWh")),
        ("Solar used at home", _fmt(t.self_consumption_percent, "%")),
    ]
    if body.peak_day is not None:
        rows.append(("Busiest day", f"{body.peak_day.date.isoformat()} ({_fmt(body.peak_day.kwh, ' kWh')})"))
    if body.best_solar_day is not None:
        rows.append(("Best solar day", f"{body.best_solar_day.date.isoformat()} ({_fmt(body.best_solar_day.kwh, ' kWh')})"))
    return rows


def render_html(body: ReportBody) -> str:
    totals = "".join(f'<tr><td>{e(k)}</td><td class="n">{e(v)}</td></tr>' for k, v in _rows(body))

    comparison = ""
    if body.comparison is not None:
        c = body.comparison
        lines = (
            ("Solar generated", c.generation_change_percent, "%"),
            ("Home used", c.consumption_change_percent, "%"),
            ("Bought from grid", c.import_change_percent, "%"),
            ("Sent to grid", c.export_change_percent, "%"),
            ("Solar used at home", c.self_consumption_change_points, " points"),
        )
        rows = "".join(f'<tr><td>{e(k)}</td><td class="n">{e(_signed(v, u))}</td></tr>' for k, v, u in lines)
        comparison = (
            f"<h2>Compared with {e(c.previous_label)}</h2><table>{rows}</table>"
            f"<small>{e(c.basis.capitalize())}; {e(c.previous_days_with_data)} days with data in the earlier period.</small>"
        )

    bill = ""
    if body.bill is not None:
        b = body.bill
        note = "" if b.tariff_verified else '<div class="warn">Estimate: the tariff used is not an official tariff order.</div>'
        banked = (
            f" Banked units: {e(b.banked_units_in_kwh)} kWh brought in, {e(b.banked_units_out_kwh)} kWh carried on."
            if b.banked_units_in_kwh or b.banked_units_out_kwh
            else ""
        )
        payout = (
            f" Paid by the DISCOM for exported solar, outside the bill: about {e(f'{b.export_payout_inr:,.0f}')} INR."
            if b.export_payout_inr
            else ""
        )
        bill = (
            f"<h2>{e(bill_title(body.kind))}</h2><p><strong>about {e(f'{b.total_inr:,.0f}')} INR</strong> "
            f"for {e(b.days)} days with readings.</p>{note}"
            f"<small>Energy {e(f'{b.energy_charge_inr:,.0f}')} INR, fixed {e(f'{b.fixed_charge_inr:,.0f}')} INR, "
            f"export credit {e(f'{b.export_credit_inr:,.0f}')} INR. Tariff: {e(b.tariff_id)}.{banked}{payout}</small>"
        )

    insights = ""
    if body.insights:
        insights = "<h2>What stood out</h2><ul>" + "".join(f"<li>{e(i.text)}</li>" for i in body.insights) + "</ul>"
    warnings = "".join(f'<div class="warn">{e(w)}</div>' for w in body.warnings)

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{e(CSP)}">'
        f"<title>{e(body.label)} energy report</title><style>{_STYLE}</style></head><body><main>"
        f"<h1>Your {e(body.kind)} energy report</h1><p class=\"sub\">{e(body.label)} ({e(body.timezone)})</p>"
        f"<p>{e(body.narrative)}</p>{warnings}"
        f"<h2>Totals</h2><table>{totals}</table>{comparison}{bill}{insights}"
        f"<p><small>Readings for {e(body.coverage.days_with_data)} of {e(body.coverage.days_expected)} days.</small></p>"
        "</main></body></html>"
    )


def render_text(body: ReportBody) -> str:
    lines = [f"Your {body.kind} energy report: {body.label} ({body.timezone})", "", body.narrative, ""]
    lines += [f"{k}: {v}" for k, v in _rows(body)]
    if body.comparison is not None:
        c = body.comparison
        lines += ["", f"Compared with {c.previous_label} ({c.basis}):"]
        lines += [
            f"  Solar generated: {_signed(c.generation_change_percent, '%')}",
            f"  Home used: {_signed(c.consumption_change_percent, '%')}",
            f"  Bought from grid: {_signed(c.import_change_percent, '%')}",
            f"  Sent to grid: {_signed(c.export_change_percent, '%')}",
            f"  Solar used at home: {_signed(c.self_consumption_change_points, ' points')}",
        ]
    if body.bill is not None:
        lines += ["", f"{bill_title(body.kind)}: about {body.bill.total_inr:,.0f} INR for {body.bill.days} days with readings."]
        if body.bill.export_payout_inr:
            lines.append(f"Paid by the DISCOM for exported solar, outside the bill: about {body.bill.export_payout_inr:,.0f} INR.")
        if body.bill.banked_units_out_kwh:
            lines.append(f"Banked units carried to next month: {body.bill.banked_units_out_kwh} kWh.")
        if not body.bill.tariff_verified:
            lines.append("Estimate: the tariff used is not an official tariff order.")
    if body.insights:
        lines += ["", "What stood out:"] + [f"  - {i.text}" for i in body.insights]
    if body.warnings:
        lines += [""] + [f"Note: {w}" for w in body.warnings]
    return "\n".join(lines) + "\n"
