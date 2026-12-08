"""Reports: banked units carried month to month, the weekly "grid cost" wording, and report coverage in the API summary."""
from __future__ import annotations

from datetime import date

from app.agents_platform.ambient.history import sum_days
from app.agents_platform.ambient.reporter import runner as runner_module
from app.agents_platform.ambient.reporter.bill import estimate_bill
from app.agents_platform.ambient.reporter.models import bill_title
from app.agents_platform.ambient.reporter.periods import PeriodKind, last_complete_period, previous_period
from app.agents_platform.ambient.reporter.render import render_html, render_text
from app.agents_platform.ambient.reporter.schemas import ReportSummaryOut
from tests.test_reporter_engine import bill, report, week_days
from tests.test_reporter_service_api import gateway, make_user, reports, runner_for, stored_body, target

ALPHA = "Illustrative DISCOM Alpha"  # net metering that banks units
OCTOBER = last_complete_period(PeriodKind.MONTHLY, date(2026, 11, 1))
WEEK = last_complete_period(PeriodKind.WEEKLY, date(2026, 11, 16))


def month_totals(*, imp: float, exp: float):
    return sum_days(week_days(OCTOBER, imp=imp, exp=exp))


def test_surplus_export_is_banked_and_an_opening_balance_offsets_the_next_months_import():
    surplus = estimate_bill(
        totals=month_totals(imp=2.0, exp=5.0), period=OCTOBER, discom=ALPHA, flat_rate=None, export_credit=None, sanctioned_load_kw=5.0
    )
    assert surplus is not None and surplus.banked_units_in_kwh == 0.0
    assert surplus.banked_units_out_kwh == 93.0, "31 days x 3 kWh more export than import"

    without = estimate_bill(
        totals=month_totals(imp=5.0, exp=2.0), period=OCTOBER, discom=ALPHA, flat_rate=None, export_credit=None, sanctioned_load_kw=5.0
    )
    with_balance = estimate_bill(
        totals=month_totals(imp=5.0, exp=2.0), period=OCTOBER, discom=ALPHA, flat_rate=None, export_credit=None,
        sanctioned_load_kw=5.0, banked_units_in=surplus.banked_units_out_kwh,
    )
    assert with_balance.banked_units_in_kwh == 93.0
    assert with_balance.total_inr < without.total_inr, "banked units offset the import they are carried into"
    assert with_balance.banked_units_out_kwh == 0.0, "93 banked units are used up by 93 net imported units"


async def test_the_monthly_run_opens_with_the_balance_the_previous_monthly_report_carried_out(db_session, monkeypatch):
    user = await make_user(db_session)
    gw = await gateway(days=70)
    seen: list[float] = []
    real = runner_module.estimate_bill

    def spy(**kw):
        seen.append(kw["banked_units_in"])
        out = real(**kw)
        return out.model_copy(update={"banked_units_out_kwh": 12.5}) if out is not None else None

    monkeypatch.setattr(runner_module, "estimate_bill", spy)
    september = previous_period(OCTOBER)
    await runner_for(gw).run(db_session, target(user), september)
    await runner_for(gw).run(db_session, target(user), OCTOBER)
    await runner_for(gw).run(db_session, target(user), WEEK)

    assert seen == [0.0, 12.5, 0.0], "September opens empty, October opens with September's 12.5, a week never banks"
    october = next(r for r in await reports(db_session) if r.period_key == "2026-10")
    assert "12.5 banked units carry over to next month" in stored_body(october).narrative


def test_a_weekly_report_talks_about_grid_cost_and_a_monthly_one_about_the_bill():
    week = report(WEEK, week_days(WEEK), bill_out=bill())
    assert "estimated grid cost" in week.narrative and "electricity bill" not in week.narrative
    assert "Estimated grid cost" in render_html(week) and "Estimated grid cost: about 420 INR" in render_text(week)
    assert bill_title("weekly") == "Estimated grid cost" and bill_title("monthly") == "Estimated bill"

    month = report(OCTOBER, week_days(OCTOBER), bill_out=bill().model_copy(update={"banked_units_out_kwh": 4.0}))
    assert "estimated electricity bill" in month.narrative and "4.0 banked units carry over" in month.narrative
    assert "Banked units carried to next month: 4.0 kWh." in render_text(month)


async def test_the_summary_says_how_many_days_the_report_covers(db_session):
    user = await make_user(db_session)
    await runner_for(await gateway(days=24)).run(db_session, target(user), WEEK)
    (row,) = await reports(db_session)
    summary = ReportSummaryOut.from_row(row)
    assert (summary.days_with_data, summary.days_expected) == (7, 7)
