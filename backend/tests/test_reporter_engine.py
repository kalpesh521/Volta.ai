"""The Reporter's pure parts: period boundaries, the report engine, the bill estimate and the HTML/text renderers."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

import pytest

from app.agents_platform.ambient.common import local_day, service_zone
from app.agents_platform.ambient.history import DayTotals, sum_days
from app.agents_platform.ambient.reporter.bill import estimate_bill
from app.agents_platform.ambient.reporter.engine import (
    ReportThresholds,
    build_comparison,
    build_report,
    pct_change,
)
from app.agents_platform.ambient.reporter.models import BillOut, InsightOut, ReportBody
from app.agents_platform.ambient.reporter.periods import (
    Period,
    PeriodKind,
    last_complete_period,
    period_containing,
    previous_period,
)
from app.agents_platform.ambient.reporter.render import CSP, render_html, render_text
from app.modules.assistant.domain.grounding import check_grounding

W, M = PeriodKind.WEEKLY, PeriodKind.MONTHLY


def day(d: date, *, solar=10.0, use=12.0, imp=4.0, exp=2.0, readings=288) -> DayTotals:
    return DayTotals(d, solar, use, imp, exp, peak_load_kw=2.0, reading_count=readings)


def week_days(period: Period, **kw) -> list[DayTotals]:
    return [day(d, **kw) for d in period.days]


def bill(*, verified=False, total=420.0, fallback=False) -> BillOut:
    return BillOut(total_inr=total, import_kwh=28.0, export_kwh=14.0, days=7, tariff_id="msedcl-res", tariff_discom="MSEDCL",
                   tariff_verified=verified, tariff_is_fallback=fallback, energy_charge_inr=380.0, fixed_charge_inr=40.0, export_credit_inr=0.0)


def report(period: Period, days, previous=(), *, bill_out=None, **kw) -> ReportBody:
    return build_report(period=period, timezone="Asia/Kolkata", days=days, previous_days=previous,
                        previous_period=previous_period(period), bill=bill_out, **kw)


# ----------------------------------------------------------------------------- periods


@pytest.mark.parametrize(
    "today, start, end, key",
    [
        (date(2026, 11, 16), date(2026, 11, 9), date(2026, 11, 15), "2026-W46"),  # Monday: the week that just ended
        (date(2026, 11, 15), date(2026, 11, 2), date(2026, 11, 8), "2026-W45"),  # Sunday: this week is not over yet
        (date(2026, 11, 18), date(2026, 11, 9), date(2026, 11, 15), "2026-W46"),
        (date(2026, 1, 5), date(2025, 12, 29), date(2026, 1, 4), "2026-W01"),  # ISO week 1 starts in the previous year
        (date(2027, 1, 4), date(2026, 12, 28), date(2027, 1, 3), "2026-W53"),  # and a 53-week year
    ],
)
def test_the_last_complete_week_is_monday_to_sunday_and_never_the_current_one(today, start, end, key):
    period = last_complete_period(W, today)
    assert (period.start, period.end, period.key) == (start, end, key)
    assert period.start.weekday() == 0 and period.end.weekday() == 6 and period.length == 7


@pytest.mark.parametrize(
    "today, start, end, length, key",
    [
        (date(2026, 11, 1), date(2026, 10, 1), date(2026, 10, 31), 31, "2026-10"),
        (date(2026, 11, 30), date(2026, 10, 1), date(2026, 10, 31), 31, "2026-10"),  # the current month is never reported
        (date(2026, 3, 1), date(2026, 2, 1), date(2026, 2, 28), 28, "2026-02"),
        (date(2028, 3, 1), date(2028, 2, 1), date(2028, 2, 29), 29, "2028-02"),  # a leap year
        (date(2026, 5, 1), date(2026, 4, 1), date(2026, 4, 30), 30, "2026-04"),
        (date(2026, 1, 5), date(2025, 12, 1), date(2025, 12, 31), 31, "2025-12"),  # across the year
    ],
)
def test_the_last_complete_month_follows_the_calendar_including_month_ends(today, start, end, length, key):
    period = last_complete_period(M, today)
    assert (period.start, period.end, period.length, period.key) == (start, end, length, key)
    assert period.days[0] == start and period.days[-1] == end and len(period.days) == length


def test_the_previous_period_is_the_one_right_before_it():
    assert previous_period(last_complete_period(M, date(2026, 3, 1))).key == "2026-01"
    assert previous_period(last_complete_period(M, date(2026, 1, 5))).key == "2025-11"
    week = last_complete_period(W, date(2026, 11, 16))
    before = previous_period(week)
    assert before.end == week.start - timedelta(days=1) and before.length == 7 and before.key == "2026-W45"
    assert period_containing(W, date(2026, 11, 11)) == week


def test_labels_read_naturally_and_name_both_years_when_a_week_spans_them():
    assert last_complete_period(W, date(2026, 11, 16)).label == "9 Nov to 15 Nov 2026"
    assert last_complete_period(W, date(2026, 1, 5)).label == "29 Dec 2025 to 4 Jan 2026"
    assert last_complete_period(M, date(2026, 11, 1)).label == "October 2026"


def test_the_service_zone_decides_what_today_is_for_a_run_just_after_midnight_in_india():
    ist = service_zone("Asia/Kolkata")
    just_after_midnight_in_india = datetime(2026, 11, 15, 19, 0, tzinfo=timezone.utc)  # Sunday in UTC, 00:30 Monday in IST
    assert just_after_midnight_in_india.date() == date(2026, 11, 15)
    assert local_day(just_after_midnight_in_india, ist) == date(2026, 11, 16)
    assert last_complete_period(W, local_day(just_after_midnight_in_india, ist)).key == "2026-W46"
    assert last_complete_period(W, just_after_midnight_in_india.date()).key == "2026-W45", "the UTC date would have been a week early"
    assert local_day(datetime(2026, 11, 14, 20, 0), ist) == date(2026, 11, 15), "a naive time is taken as UTC"
    month_edge = datetime(2026, 10, 31, 19, 0, tzinfo=timezone.utc)  # 00:30 on 1 November in India
    assert last_complete_period(M, local_day(month_edge, ist)).key == "2026-10"
    assert last_complete_period(M, month_edge.date()).key == "2026-09"


# ----------------------------------------------------------------------------- totals, coverage, honesty


def test_totals_peak_day_and_self_consumption_come_from_the_days_with_data():
    period = last_complete_period(W, date(2026, 11, 16))
    days = [day(d, solar=10.0, use=12.0 + i, imp=4.0, exp=2.0) for i, d in enumerate(period.days)]

    body = report(period, days)

    assert (body.totals.generation_kwh, body.totals.export_kwh, body.totals.import_kwh) == (70.0, 14.0, 28.0)
    assert body.totals.consumption_kwh == 105.0
    assert body.totals.self_consumption_percent == 80.0  # (70 - 14) / 70
    assert body.peak_day.date == period.end and body.peak_day.kwh == 18.0
    assert body.coverage.days_expected == 7 and body.coverage.days_with_data == 7 and body.warnings == []


def test_self_consumption_is_none_when_nothing_was_generated_and_clamped_when_export_exceeds_it():
    period = last_complete_period(W, date(2026, 11, 16))
    night = report(period, week_days(period, solar=0.0, exp=0.0))
    assert night.totals.self_consumption_percent is None and "stayed at home" not in night.narrative
    odd = report(period, week_days(period, solar=5.0, exp=6.0))
    assert odd.totals.self_consumption_percent == 0.0


def test_a_day_without_readings_is_a_gap_not_a_day_of_zero():
    period = last_complete_period(W, date(2026, 11, 16))
    days = [day(d) for d in period.days[:4]]

    body = report(period, days)

    assert body.coverage.days_with_data == 4 and body.totals.generation_kwh == 40.0
    assert any("Only 4 of 7 days" in w for w in body.warnings)
    assert "4 of 7 days" in body.narrative


def test_a_period_with_no_days_cannot_be_reported():
    period = last_complete_period(W, date(2026, 11, 16))
    with pytest.raises(ValueError):
        report(period, [])


def test_ties_for_the_peak_day_go_to_the_earliest_day():
    period = last_complete_period(W, date(2026, 11, 16))
    body = report(period, week_days(period, use=9.0))
    assert body.peak_day.date == period.start and body.best_solar_day.date == period.start


# ----------------------------------------------------------------------------- the comparison


def test_the_comparison_uses_averages_per_day_with_data_so_missing_days_do_not_look_like_a_drop():
    current, earlier = last_complete_period(W, date(2026, 11, 16)), last_complete_period(W, date(2026, 11, 9))
    now_days = [day(d, solar=12.0, imp=3.0) for d in current.days]  # 7 days
    then_days = [day(d, solar=10.0, imp=4.0) for d in earlier.days[:3]]  # only 3 days, same daily level as 10 / 4

    body = report(current, now_days, then_days)

    c = body.comparison
    assert c.generation_change_percent == 20.0 and c.import_change_percent == -25.0
    assert c.previous_days_with_data == 3 and c.basis == "average per day with data"
    assert any("comparison period had readings for 3 of 7 days" in w for w in body.warnings)


def test_a_change_from_nothing_is_none_not_infinity_and_no_previous_means_no_comparison():
    assert pct_change(5.0, 0.0) is None and pct_change(5.0, 1e-12) is None
    assert pct_change(12.0, 10.0) == 20.0 and pct_change(8.0, 10.0) == -20.0
    period = last_complete_period(W, date(2026, 11, 16))
    assert report(period, week_days(period)).comparison is None
    earlier = last_complete_period(W, date(2026, 11, 9))
    zero_export = report(period, week_days(period, exp=3.0), week_days(earlier, exp=0.0))
    assert zero_export.comparison.export_change_percent is None


def test_self_consumption_change_is_in_points_and_none_when_either_side_has_no_solar():
    current, earlier = last_complete_period(W, date(2026, 11, 16)), last_complete_period(W, date(2026, 11, 9))
    c = build_comparison(sum_days(week_days(current, exp=1.0)), sum_days(week_days(earlier, exp=3.0)), "x")
    assert c.self_consumption_change_points == 20.0  # 90% against 70%
    nosun = build_comparison(sum_days(week_days(current, solar=0.0, exp=0.0)), sum_days(week_days(earlier)), "x")
    assert nosun.self_consumption_change_points is None


# ----------------------------------------------------------------------------- the bill and its flag


def test_the_bill_flag_is_carried_into_the_body_the_narrative_and_the_warnings():
    period = last_complete_period(W, date(2026, 11, 16))
    unverified = report(period, week_days(period), bill_out=bill(verified=False))
    assert unverified.unverified is True and unverified.bill.total_inr == 420.0
    assert "about 420 INR" in unverified.narrative and "not an official tariff order" in unverified.narrative
    assert any("illustrative tariff" in w for w in unverified.warnings)

    verified = report(period, week_days(period), bill_out=bill(verified=True))
    assert verified.unverified is False and "official tariff order" not in verified.narrative
    assert not any("illustrative" in w for w in verified.warnings)

    fallback = report(period, week_days(period), bill_out=bill(fallback=True))
    assert any("fallback tariff" in w for w in fallback.warnings)
    assert report(period, week_days(period)).bill is None


def test_the_bill_estimate_comes_from_the_tariff_engine_and_is_prorated_to_the_days_measured():
    period = last_complete_period(W, date(2026, 11, 16))
    totals = sum_days(week_days(period, imp=10.0, exp=0.0))
    one_week = estimate_bill(totals=totals, period=period, discom="MSEDCL", flat_rate=None, export_credit=None, sanctioned_load_kw=5.0)
    assert one_week is not None and one_week.days == 7 and one_week.total_inr > 0
    assert one_week.tariff_verified is False, "the shipped tables are illustrative"

    three_days = sum_days(week_days(period, imp=10.0, exp=0.0)[:3])
    short = estimate_bill(totals=three_days, period=period, discom="MSEDCL", flat_rate=None, export_credit=None, sanctioned_load_kw=5.0)
    assert short.days == 3 and short.import_kwh == 30.0 and short.fixed_charge_inr < one_week.fixed_charge_inr

    assert estimate_bill(totals=sum_days([]), period=period, discom="MSEDCL", flat_rate=None, export_credit=None, sanctioned_load_kw=None) is None


def test_an_unknown_discom_falls_back_to_the_home_flat_rate_and_says_so():
    period = last_complete_period(W, date(2026, 11, 16))
    totals = sum_days(week_days(period, imp=10.0, exp=2.0))
    out = estimate_bill(totals=totals, period=period, discom="NO_SUCH_DISCOM", flat_rate=8.0, export_credit=3.0, sanctioned_load_kw=None)
    assert out.tariff_is_fallback is True and out.tariff_verified is False and out.total_inr > 0


# ----------------------------------------------------------------------------- insights


def test_each_insight_fires_only_past_its_threshold_and_never_more_than_three():
    current, earlier = last_complete_period(W, date(2026, 11, 16)), last_complete_period(W, date(2026, 11, 9))
    flat = report(current, week_days(current), week_days(earlier))
    assert flat.insights == []

    sc_up = report(current, week_days(current, exp=0.5), week_days(earlier, exp=3.0))
    assert [i.code for i in sc_up.insights][0] == "self_consumption_change" and "up" in sc_up.insights[0].text

    import_down = report(current, week_days(current, imp=2.0), week_days(earlier, imp=4.0))
    assert "import_change" in [i.code for i in import_down.insights] and "less" in next(i for i in import_down.insights if i.code == "import_change").text

    busy = [day(d, use=10.0) for d in current.days]
    busy[2] = day(current.days[2], use=20.0)
    peak = report(current, busy)
    assert [i.code for i in peak.insights] == ["peak_day"] and "above your daily average" in peak.insights[0].text

    export_heavy = report(current, week_days(current, solar=10.0, exp=4.0))
    assert "high_export" in [i.code for i in export_heavy.insights]

    everything = report(
        current,
        [day(d, solar=10.0, use=10.0 if i != 2 else 25.0, imp=2.0, exp=4.0) for i, d in enumerate(current.days)],
        week_days(earlier, solar=10.0, exp=1.0, imp=4.0),
    )
    assert len(everything.insights) == 3, "capped"
    assert [i.code for i in everything.insights] == ["self_consumption_change", "import_change", "peak_day"], "fixed priority order"


def test_a_short_period_gives_no_peak_day_insight_and_custom_thresholds_apply():
    current = last_complete_period(W, date(2026, 11, 16))
    days = [day(d, use=10.0) for d in current.days[:2]]
    days[1] = day(current.days[1], use=30.0)
    assert not [i for i in report(current, days).insights if i.code == "peak_day"]
    strict = ReportThresholds(self_consumption_points=50.0)
    earlier = last_complete_period(W, date(2026, 11, 9))
    assert not report(current, week_days(current, exp=0.5), week_days(earlier, exp=3.0), thresholds=strict).insights


def test_the_same_data_always_gives_the_same_report():
    period = last_complete_period(W, date(2026, 11, 16))
    days = [day(d, use=10.0 + i) for i, d in enumerate(period.days)]
    assert report(period, days).model_dump_json() == report(period, list(reversed(days))).model_dump_json()


# ----------------------------------------------------------------------------- the narrative is grounded in the body


def test_every_number_in_the_deterministic_narrative_and_insights_is_in_the_body():
    current, earlier = last_complete_period(W, date(2026, 11, 16)), last_complete_period(W, date(2026, 11, 9))
    days = [day(d, solar=10.37, use=10.0 if i != 2 else 25.0, imp=2.0, exp=4.21) for i, d in enumerate(current.days)]
    body = report(current, days, week_days(earlier, solar=10.0, exp=1.0, imp=4.0), bill_out=bill())
    facts = [body.model_dump(mode="json")]

    for text in [body.narrative, *(i.text for i in body.insights)]:
        check = check_grounding({"observation": text}, facts=facts)
        assert check.ok, f"{check.ungrounded} in {text!r}"


# ----------------------------------------------------------------------------- rendering


class _Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.attrs: list[tuple[str, str | None]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs.extend(attrs)


ALLOWED_TAGS = {"html", "head", "meta", "title", "style", "body", "main", "h1", "h2", "p", "table", "tr", "td", "th", "ul", "li", "div", "small", "strong"}
HOSTILE = '<script>alert(1)</script><img src=x onerror=alert(2)> & "quoted" \'single\''


def hostile_body() -> ReportBody:
    period = last_complete_period(W, date(2026, 11, 16))
    body = report(period, week_days(period), week_days(previous_period(period)), bill_out=bill())
    return body.model_copy(update={
        "label": HOSTILE,
        "timezone": HOSTILE,
        "narrative": f"Narrative {HOSTILE}",
        "warnings": [f"Warning {HOSTILE}"],
        "insights": [InsightOut(code="x", text=f"Insight {HOSTILE}")],
        "comparison": body.comparison.model_copy(update={"previous_label": HOSTILE}),
        "bill": body.bill.model_copy(update={"tariff_id": HOSTILE}),
    })


def test_html_escapes_everything_so_no_markup_from_the_body_ever_becomes_a_tag():
    page = render_html(hostile_body())

    assert "<script" not in page and "<img" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "&amp;" in page and "&quot;quoted&quot;" in page
    parsed = _Tags()
    parsed.feed(page)
    assert parsed.tags <= ALLOWED_TAGS, parsed.tags - ALLOWED_TAGS
    assert not [a for a in parsed.attrs if a[0].startswith("on")], "no event-handler attribute"


def test_the_page_is_self_contained_and_locked_down():
    period = last_complete_period(W, date(2026, 11, 16))
    page = render_html(report(period, week_days(period), bill_out=bill()))
    assert f'content="{CSP.replace(chr(39), "&#x27;")}"' in page and "default-src &#x27;none&#x27;" in page
    for forbidden in ("http://", "https://", "<link", "<script", "<iframe", "<form", "src="):
        assert forbidden not in page
    assert page.startswith("<!doctype html>") and 'lang="en"' in page


def test_a_normal_report_renders_the_numbers_the_comparison_the_bill_and_the_caveat():
    period = last_complete_period(W, date(2026, 11, 16))
    body = report(period, week_days(period), week_days(previous_period(period), solar=8.0), bill_out=bill())
    page, text = render_html(body), render_text(body)

    for expected in ("70 kWh", "9 Nov to 15 Nov 2026", "Compared with 2 Nov to 8 Nov 2026", "about 420 INR", "not an official tariff order", "7 of 7 days"):
        assert expected in page, expected
    assert "+25%" in page and "n/a" not in page
    assert "Estimated grid cost: about 420 INR" in text and "Compared with 2 Nov to 8 Nov 2026" in text and "<" not in text


def test_text_output_keeps_text_as_text_and_the_page_handles_a_report_without_comparison_or_bill():
    period = last_complete_period(W, date(2026, 11, 16))
    body = report(period, week_days(period, solar=0.0, exp=0.0))
    page = render_html(body)
    assert "n/a" in page and "Estimated grid cost" not in page and "Compared with" not in page
    assert "<script>" in render_text(hostile_body()), "plain text is not HTML: it is served as text/plain, never interpreted"
