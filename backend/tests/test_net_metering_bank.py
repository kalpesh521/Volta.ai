"""Net-metering unit bank: calendar, banking rule, position from daily meter totals, and /energy/me/net-metering."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents_platform.agents.bill_tariff.banking import (
    CycleUsage,
    DailyMeter,
    bank_units,
    banking_unavailable_reason,
    billing_cycle,
    cycles_between,
    net_metering_position,
    settlement_year,
)
from app.agents_platform.agents.bill_tariff.home import HomeTariff, table_from_home
from app.agents_platform.agents.bill_tariff.models import ExportRules
from app.modules.billing.service import IST, BillingService, net_metering_out
from app.modules.energy.deps import get_energy_service
from main import app
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import HYBRID_SYSTEM, complete_hybrid_onboarding

D = Decimal


def nm_table(rate="3.00", cycle="monthly", month=None, **kw):
    table = table_from_home(HomeTariff(energy_charge_inr_per_kwh=D(8), export_credit_inr_per_kwh=D(3),
                                       meter_type="Net metering", surplus_settlement_inr_per_kwh=D(rate),
                                       billing_cycle=cycle, **kw))
    if month is not None:
        table = table.model_copy(update={"export": table.export.model_copy(update={"settlement_month": month})})
    return table


def cyc(imp, exp, settles=False, start=date(2026, 4, 1)):
    return CycleUsage(start=start, end=start, import_kwh=D(imp), export_kwh=D(exp), days=30, days_with_data=30,
                      settles=settles)


# --------------------------------------------------------------------------- calendar


def test_settlement_year_defaults_to_april_march():
    assert ExportRules(mode="net_metering", bank_units=True).settlement_month == 3
    assert settlement_year(date(2026, 12, 8)) == (date(2026, 4, 1), date(2027, 3, 31))
    assert settlement_year(date(2027, 3, 31)) == (date(2026, 4, 1), date(2027, 3, 31))
    assert settlement_year(date(2027, 4, 1)) == (date(2027, 4, 1), date(2028, 3, 31))
    assert settlement_year(date(2026, 6, 15), 12) == (date(2026, 1, 1), date(2026, 12, 31))
    with pytest.raises(ValueError):
        ExportRules(mode="net_metering", bank_units=True, settlement_month=13)


def test_billing_cycles_monthly_and_bimonthly():
    assert billing_cycle(date(2026, 12, 8)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert billing_cycle(date(2028, 2, 10)) == (date(2028, 2, 1), date(2028, 2, 29))
    # Bimonthly pairs run from the settlement-year start: Apr-May ... Dec-Jan, Feb-Mar.
    assert billing_cycle(date(2026, 12, 8), "bimonthly") == (date(2026, 12, 1), date(2027, 1, 31))
    assert billing_cycle(date(2027, 1, 20), "bimonthly") == (date(2026, 12, 1), date(2027, 1, 31))
    assert billing_cycle(date(2027, 3, 31), "bimonthly") == (date(2027, 2, 1), date(2027, 3, 31))
    assert cycles_between(date(2026, 9, 10), date(2026, 11, 2)) == [
        (date(2026, 9, 1), date(2026, 9, 30)), (date(2026, 10, 1), date(2026, 10, 31)),
        (date(2026, 11, 1), date(2026, 11, 30)),
    ]


# --------------------------------------------------------------------------- the banking rule


def test_surplus_is_banked_and_used_up_by_later_import():
    banks = bank_units([cyc(100, 160), cyc(120, 150), cyc(200, 50), cyc(80, 10)], nm_table())
    # Cycle 1: 60 surplus banked. Cycle 2: 30 more -> 90. Cycle 3: needs 150, bank covers 90, 60 billed.
    assert [b.banked_out_kwh for b in banks] == [D(60), D(90), D(0), D(0)]
    assert [b.banked_in_kwh for b in banks] == [D(0), D(60), D(90), D(0)]
    assert [b.billed_kwh for b in banks] == [D(0), D(0), D(60), D(70)]
    assert banks[2].net_kwh == D(150)


def test_bank_only_partly_used_carries_the_rest():
    banks = bank_units([cyc(50, 10)], nm_table(), opening_kwh=D(100))
    assert banks[0].banked_out_kwh == D(60) and banks[0].billed_kwh == D(0)


def test_settlement_cycle_pays_leftover_units_at_the_settlement_rate_and_resets():
    banks = bank_units([cyc(100, 140), cyc(100, 130, settles=True), cyc(100, 120)], nm_table(rate="2.90"))
    assert banks[1].banked_in_kwh == D(40)
    assert banks[1].settled_kwh == D(70) and banks[1].settled_inr == D("203.00")
    assert banks[1].banked_out_kwh == D(0)
    assert banks[2].banked_in_kwh == D(0) and banks[2].banked_out_kwh == D(20)  # new year starts from zero
    assert banks[0].settled_kwh == D(0)


@pytest.mark.parametrize("meter,mode,word", [
    ("No export", "no_export", "does not pay"),
    ("Gross metering", "gross_metering", "gross metering"),
])
def test_tariffs_without_banking_are_not_applicable(meter, mode, word):
    table = table_from_home(HomeTariff(energy_charge_inr_per_kwh=D(8), export_credit_inr_per_kwh=D(3), meter_type=meter))
    reason = banking_unavailable_reason(table)
    assert reason and word in reason
    with pytest.raises(ValueError):
        bank_units([cyc(1, 2)], table)
    out = net_metering_out("h", table, [], today=date(2026, 12, 8), history_start=date(2026, 9, 10),
                           as_of=datetime(2026, 12, 8, tzinfo=IST))
    assert out.applicable is False and out.settlement_mode == mode and out.banked_kwh_now is None


def test_net_billing_is_not_applicable():
    table = nm_table(settlement_mode="net_billing")
    assert "net billing" in banking_unavailable_reason(table)
    assert banking_unavailable_reason(nm_table()) is None


def test_no_grid_tariff_is_not_applicable():
    out = net_metering_out("h", None, [], today=date(2026, 12, 8), history_start=date(2026, 9, 10),
                           as_of=datetime(2026, 12, 8, tzinfo=IST))
    assert out.applicable is False and out.settlement_mode is None and "no grid tariff" in out.reason


# --------------------------------------------------------------------------- position from daily totals


def days(start: date, end: date, imp=5.0, exp=8.0, missing=frozenset()):
    out, d = [], start
    while d <= end:
        out.append(DailyMeter(d, D(str(imp)), D(str(exp)), d not in missing))
        d += timedelta(days=1)
    return out


def test_position_counts_only_from_the_history_window_and_says_earlier_banking_is_unknown():
    today, history = date(2026, 12, 8), date(2026, 9, 10)
    pos = net_metering_position(days(date(2026, 9, 1), today), nm_table(), today=today, history_start=history)
    assert pos.since == history and pos.opening_known is False
    assert (pos.cycle_start, pos.cycle_end) == (date(2026, 12, 1), date(2026, 12, 31))
    # Sep 10-30 (21 d), Oct (31), Nov (30): 3 kWh/day surplus each day -> 63 + 93 + 90 = 246 carried in.
    assert [c.usage.days for c in pos.past_cycles] == [21, 31, 30]
    assert pos.banked_kwh_carried_in == D(246)
    assert pos.this_cycle.usage.import_kwh == D(40) and pos.this_cycle.usage.export_kwh == D(64)
    assert pos.banked_kwh_now == D(270) and pos.value_at_settlement_inr == D("810.00")
    assert pos.settlement_date == date(2027, 3, 31)
    assert (pos.days_with_data, pos.days) == (90, 90)
    assert any("not known" in n for n in pos.notes) and any("April to March" in n for n in pos.notes)


def test_position_from_the_settlement_year_start_is_known_and_ignores_last_year():
    today = date(2026, 5, 20)
    data = days(date(2026, 3, 1), today, imp=10, exp=4)  # March data is last settlement year: ignored
    pos = net_metering_position(data, nm_table(), today=today, history_start=date(2026, 2, 20))
    assert pos.since == date(2026, 4, 1) and pos.opening_known is True
    assert pos.banked_kwh_carried_in == D(0) and pos.banked_kwh_now == D(0)
    assert pos.this_cycle.usage.import_kwh == D(200) and pos.this_cycle.billed_kwh == D(120)


def test_import_in_the_running_cycle_draws_the_bank_down():
    today = date(2026, 12, 8)
    data = days(date(2026, 11, 1), date(2026, 11, 30), imp=2, exp=5) + days(date(2026, 12, 1), today, imp=12, exp=2)
    pos = net_metering_position(data, nm_table(), today=today, history_start=date(2026, 9, 10))
    assert pos.banked_kwh_carried_in == D(90)
    assert pos.banked_kwh_now == D(10)  # 90 + 16 export - 96 import


def test_partial_coverage_counts_missing_days_as_zero_and_says_so():
    today = date(2026, 12, 8)
    missing = {date(2026, 12, 3), date(2026, 12, 4)}
    pos = net_metering_position(days(date(2026, 12, 1), today, missing=missing), nm_table(), today=today,
                                history_start=date(2026, 9, 10))
    assert pos.this_cycle.usage.days == 8 and pos.this_cycle.usage.days_with_data == 6
    assert pos.this_cycle.usage.export_kwh == D(48)  # not scaled up
    assert pos.days == 90 and pos.days_with_data == 6
    assert any("6 of 90 days" in n for n in pos.notes)


def test_custom_settlement_month_and_bimonthly_cycle():
    today = date(2026, 12, 8)
    pos = net_metering_position(days(date(2026, 9, 1), today), nm_table(cycle="bimonthly", month=12), today=today,
                                history_start=date(2026, 9, 10))
    assert pos.settlement_date == date(2026, 12, 31)
    assert (pos.cycle_start, pos.cycle_end) == (date(2026, 11, 1), date(2026, 12, 31))
    assert not any("April to March" in n for n in pos.notes)


def test_out_maps_position_to_the_api_shape():
    today = date(2026, 12, 8)
    summaries = [SimpleNamespace(date=d.day, grid_import_kwh=5.0, grid_export_kwh=8.0, reading_count=10)
                 for d in days(date(2026, 9, 10), today)]
    out = net_metering_out("h", nm_table(), summaries, today=today, history_start=date(2026, 9, 10),
                           as_of=datetime(2026, 12, 8, 10, tzinfo=IST))
    assert out.applicable and out.settlement_mode == "net_metering" and out.billing_cycle == "monthly"
    assert out.banked_kwh_now == 270.0 and out.value_at_settlement_inr == 810.0 and out.value_is_estimate
    assert out.this_cycle.net_kwh == -24.0 and out.cycle.start == date(2026, 12, 1)
    assert out.coverage.days == 90 and out.since == date(2026, 9, 10) and out.opening_known is False


# --------------------------------------------------------------------------- API


class FakeEnergy:
    def __init__(self):
        self.ranges: list[tuple[date, date]] = []

    async def get_daily_range(self, household_id, start, end, system=None):
        self.ranges.append((start, end))
        n = (end - start).days + 1
        return SimpleNamespace(days=[
            SimpleNamespace(date=start + timedelta(days=i), reading_count=96, is_partial=False,
                            grid_import_kwh=4.0, grid_export_kwh=6.0, home_consumption_kwh=10.0)
            for i in range(n)
        ])


@pytest.fixture
def fake_energy():
    fake = FakeEnergy()
    app.dependency_overrides[get_energy_service] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_energy_service, None)


async def test_net_metering_api(client, fake_energy):
    headers = await auth_headers(client, "netmeter@example.com")
    home = await complete_hybrid_onboarding(client, headers)  # MSEDCL, "Net metering"
    resp = await client.get("/energy/me/net-metering", params={"household_id": home}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["household_id"] == home and body["applicable"] is True
    assert body["settlement_mode"] == "net_metering" and body["settlement_month"] == 3
    assert body["value_is_estimate"] is True and body["coverage"]["days"] == body["coverage"]["days_with_data"]
    assert body["banked_kwh_now"] == pytest.approx(2.0 * body["coverage"]["days"])
    assert body["value_at_settlement_inr"] == pytest.approx(body["banked_kwh_now"] * body["settlement_rate_inr_per_kwh"])
    assert fake_energy.ranges and all((e - s).days < 31 for s, e in fake_energy.ranges)
    assert (await client.get("/energy/me/net-metering", headers=headers)).json()["household_id"] == home  # primary


async def test_net_metering_api_access(client, fake_energy):
    headers = await auth_headers(client, "netmeter-owner@example.com")
    home = await complete_hybrid_onboarding(client, headers)
    assert (await client.get("/energy/me/net-metering", params={"household_id": home})).status_code == 401
    other = await auth_headers(client, "netmeter-other@example.com")
    resp = await client.get("/energy/me/net-metering", params={"household_id": home}, headers=other)
    assert resp.status_code == 404

    unfinished = await auth_headers(client, "netmeter-unfinished@example.com")
    created = await client.put("/onboarding/system", json=HYBRID_SYSTEM, headers=unfinished)
    hid = created.json()["household_id"]
    resp = await client.get("/energy/me/net-metering", params={"household_id": hid}, headers=unfinished)
    assert resp.status_code == 403


async def test_net_metering_api_not_applicable_for_gross_metering(client, fake_energy):
    headers = await auth_headers(client, "netmeter-gross@example.com")
    home = await complete_hybrid_onboarding(client, headers)
    grid = {"meter_type": "Gross metering", "sanctioned_load_kw": 5, "tariff_type": "Flat rate", "discom": "MSEDCL"}
    assert (await client.put("/onboarding/grid", json=grid, headers=headers, params={"household_id": home})).status_code == 200
    body = (await client.get("/energy/me/net-metering", params={"household_id": home}, headers=headers)).json()
    assert body["applicable"] is False and body["settlement_mode"] == "gross_metering" and body["reason"]
    assert fake_energy.ranges == []  # no meter reads when nothing is banked


async def test_service_reads_only_the_settlement_year_within_history():
    fake = FakeEnergy()
    service = BillingService(fake, None, None)  # type: ignore[arg-type]
    system = SimpleNamespace(household_id="h", system_type="hybrid", grid_config=SimpleNamespace(
        energy_charge_inr_per_kwh=8, export_credit_inr_per_kwh=3, sanctioned_load_kw=5, meter_type="Net metering",
        discom="MSEDCL", tariff_type="Flat rate"))
    out = await service.net_metering(system, now=datetime(2026, 5, 10, 9, tzinfo=IST))  # type: ignore[arg-type]
    assert fake.ranges[0][0] == date(2026, 4, 1) and fake.ranges[-1][1] == date(2026, 5, 10)
    assert out.opening_known is True and out.banked_kwh_now == pytest.approx(80.0)
