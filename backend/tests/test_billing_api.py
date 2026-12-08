"""Tariff settings detail, DISCOM presets, the what-if endpoint and the bill check (pure comparison + API)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents_platform.agents.bill_tariff.home import HomeTariff, TodWindowIn, table_from_home
from app.core.config import settings
from app.modules.billing.service import BillingService, MeterPeriod, compare_bill, meter_profile
from app.modules.knowledge.bills import BillFields
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding

D = Decimal
GRID = {"meter_type": "Net metering", "sanctioned_load_kw": 5, "tariff_type": "Flat rate", "discom": "MSEDCL"}
BILL_TEXT = (
    "MSEDCL Residential bill\nBill Date 05-11-2026\nBilling Period 01-10-2026 To 31-10-2026\n"
    "Tariff : 90/LT I Res 1-Phase\nSanctioned Load 3.00 KW\nUnits Consumed 245\n"
    "Amount of last bill paid Rs. 1,310.00\nNet Amount Payable Rs. 1,920.00\n"
)


@pytest.fixture
def storage_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "KNOWLEDGE_STORAGE_DIR", str(tmp_path))
    return tmp_path


# --------------------------------------------------------------------------- tariff settings


async def test_grid_detail_saves_and_serialises_as_numbers(client):
    headers = await auth_headers(client, "tariff-detail@example.com")
    await complete_hybrid_onboarding(client, headers)
    body = {
        **GRID,
        "energy_charge_inr_per_kwh": 8.5,
        "slabs": [{"upto_kwh": 100, "rate": 5.74}, {"upto_kwh": None, "rate": 11.03}],
        "fixed_charge_inr": 130, "fixed_charge_basis": "per_month",
        "electricity_duty_pct": 16, "duty_on": "energy_fixed_fac", "fac_inr_per_kwh": 0.35,
        "tod_windows": [{"label": "Solar hours", "start": "09:00", "end": "17:00", "adjust_inr_per_kwh": -0.8}],
        "settlement_mode": "net_billing", "billing_cycle": "monthly", "tariff_preset": "msedcl-residential",
    }
    saved = await client.put("/onboarding/grid", json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    grid = (await client.get("/onboarding/summary", headers=headers)).json()["grid"]
    assert grid["energy_charge_inr_per_kwh"] == 8.5 and isinstance(grid["sanctioned_load_kw"], float)
    assert grid["slabs"][1] == {"upto_kwh": None, "rate": 11.03}
    assert grid["tod_windows"][0]["adjust_inr_per_kwh"] == -0.8
    assert grid["tariff_type"] == "Time-of-use"  # follows what is priced, not the radio button
    assert grid["settlement_mode"] == "net_billing" and grid["meter_type"] == "Net metering"

    # The onboarding wizard re-saving the grid step (no detail fields) keeps the detail.
    again = await client.put("/onboarding/grid", json=GRID, headers=headers)
    assert again.status_code == 200
    grid = (await client.get("/onboarding/summary", headers=headers)).json()["grid"]
    assert grid["slabs"] and grid["fixed_charge_inr"] == 130.0

    # Sending null clears a field.
    cleared = await client.put("/onboarding/grid", json={**GRID, "slabs": None, "tod_windows": None}, headers=headers)
    assert cleared.status_code == 200
    grid = (await client.get("/onboarding/summary", headers=headers)).json()["grid"]
    assert grid["slabs"] is None and grid["tariff_type"] == "Flat rate"


async def test_grid_detail_is_validated(client):
    headers = await auth_headers(client, "tariff-invalid@example.com")
    await complete_hybrid_onboarding(client, headers)
    overlap = {**GRID, "tod_windows": [
        {"label": "A", "start": "09:00", "end": "17:00", "adjust_inr_per_kwh": -1},
        {"label": "B", "start": "16:00", "end": "20:00", "adjust_inr_per_kwh": 1},
    ]}
    resp = await client.put("/onboarding/grid", json=overlap, headers=headers)
    assert resp.status_code == 400 and "overlaps" in resp.text
    for bad in ({"sanctioned_load_kw": 0.2}, {"sanctioned_load_kw": 150}, {"energy_charge_inr_per_kwh": 30}):
        assert (await client.put("/onboarding/grid", json={**GRID, **bad}, headers=headers)).status_code == 400, bad


async def test_presets_endpoint(client):
    headers = await auth_headers(client, "tariff-presets@example.com")
    resp = await client.get("/tariffs/presets", headers=headers)
    assert resp.status_code == 200
    presets = {p["id"]: p for p in resp.json()}
    msedcl = presets["msedcl-residential"]
    assert msedcl["verified"] is False and msedcl["values"]["slabs"][0]["rate"] == 5.74
    assert msedcl["values"]["settlement_mode"] == "net_metering"
    assert (await client.get("/tariffs/presets")).status_code == 401


# --------------------------------------------------------------------------- what-if


async def test_what_if_uses_the_home_and_never_returns_a_zero_bill(client):
    headers = await auth_headers(client, "whatif@example.com")
    home = await complete_hybrid_onboarding(client, headers)
    resp = await client.post("/energy/me/what-if", json={"added_kwp": 2, "added_battery_kwh": 5}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["household_id"] == home and body["existing_kwp"] > 0 and body["yield_kwh_per_kwp_year"] == 1450
    assert body["new_monthly_bill_inr"] >= body["minimum_monthly_bill_inr"]
    assert "average monthly bill" in " ".join(body["assumptions"])  # no meter data yet: the stated bill
    assert len(body["cash_flow"]) == 25 and body["inverter_upgrade_inr"] == 0  # hybrid home already has one
    preset = await client.post("/energy/me/what-if", json={"added_kwp": 1, "tariff_preset": "tpddl-residential"}, headers=headers)
    assert preset.status_code == 200 and preset.json()["tariff_label"].startswith("Tata Power")
    bad = await client.post("/energy/me/what-if", json={"tariff_preset": "nope"}, headers=headers)
    assert bad.status_code == 400
    assert (await client.post("/energy/me/what-if", json={"added_kwp": 99}, headers=headers)).status_code == 400


# --------------------------------------------------------------------------- bill check (pure)


def table(**kw):
    base = dict(energy_charge_inr_per_kwh=D(8), export_credit_inr_per_kwh=D(3), meter_type="No export",
                fixed_charge_inr=D(100))
    base.update(kw)
    return table_from_home(HomeTariff(**base))


def fields(amount=1300.0, **kw) -> BillFields:
    base = dict(units_kwh=None, tariff_category=None, sanctioned_load_kw=None, amount_inr=amount,
                billing_period_from=date(2026, 10, 1), billing_period_to=date(2026, 10, 30))
    base.update(kw)
    return BillFields(**base)


def meter(imp=150, exp=0, have=30) -> MeterPeriod:
    return MeterPeriod(date(2026, 10, 1), date(2026, 10, 30), 30, have, D(imp), D(exp))


def check(f=None, m=None, t=None):
    return compare_bill(document_id="d", household_id="h", fields=f or fields(), meter=m if m is not None else meter(),
                        table=t or table(), sanctioned_load_kw=D(3))


def test_matching_bill_is_ok():
    # 150 x 8 + 100 fixed = 1300
    r = check()
    assert (r.status, r.flagged, r.expected_amount_inr, r.difference_inr) == ("ok", False, 1300.0, 0.0)


def test_flag_threshold_is_the_larger_of_rs_100_and_5_percent():
    assert check(fields(1399)).flagged is False  # 99 over, threshold 100
    assert check(fields(1401)).flagged is True   # 101 over
    # Bigger bill: 1000 units -> 8100; 5% = 405 beats 100
    big = meter(imp=1000)
    assert check(fields(8100 + 400), big).flagged is False
    assert check(fields(8100 + 410), big).status == "review"


def test_review_explains_unit_and_fixed_charge_differences():
    r = check(fields(1700, units_kwh=200, fixed_charge_inr=150.0))
    assert r.flagged and any("200 billed units" in n for n in r.explanations)
    assert any("fixed charge" in n for n in r.explanations)


def test_unexplained_gap_points_at_arrears():
    r = check(fields(1700))
    assert any("arrears" in n for n in r.explanations)


def test_not_enough_meter_data_says_so():
    r = check(m=meter(have=20))
    assert r.status == "not_enough_data" and "20 of the 30 days" in r.message and r.flagged is False


def test_unreadable_bill():
    r = check(fields(None))
    assert r.status == "unreadable" and "amount payable" in r.message


def test_no_tariff_for_off_grid():
    r = compare_bill(document_id="d", household_id="h", fields=fields(), meter=None, table=None, sanctioned_load_kw=None)
    assert r.status == "no_tariff"


def test_net_metering_check_mentions_banked_units():
    r = check(t=table(meter_type="Net metering"), m=meter(imp=300, exp=150))
    assert r.expected_amount_inr == 1300.0  # 150 net units x 8 + 100
    assert any("banked" in n for n in r.explanations)


# --------------------------------------------------------------------------- meter data plumbing (fake energy)


def _day(d: date, imp=5.0, exp=1.0, load=10.0, readings=100, partial=False):
    return SimpleNamespace(date=d, reading_count=readings, is_partial=partial, grid_import_kwh=imp,
                           grid_export_kwh=exp, home_consumption_kwh=load)


class FakeEnergy:
    def __init__(self, missing: set[date] = frozenset()):
        self.missing = missing
        self.ranges: list[tuple[date, date]] = []

    async def get_daily_range(self, household_id, start, end, system=None):
        self.ranges.append((start, end))
        n = (end - start).days + 1
        days = [_day(start + timedelta(days=i)) for i in range(n)]
        return SimpleNamespace(days=[d if d.date not in self.missing else _day(d.date, readings=0) for d in days])

    async def get_hourly(self, household_id, day=None, system=None, empty_if_no_data=False):
        # Import only in the evening (18-22): 1.25 kWh in each of 4 hours.
        buckets = [SimpleNamespace(grid_import_kwh=1.25 if 18 <= h < 22 else 0.0, home_consumption_kwh=0.5) for h in range(24)]
        return SimpleNamespace(buckets=buckets)


async def test_meter_period_scales_missing_days_and_splits_by_tod_band():
    energy = FakeEnergy(missing={date(2026, 10, 5), date(2026, 10, 6)})
    service = BillingService(energy, None, None)  # type: ignore[arg-type]
    tod = table(tod_windows=[TodWindowIn(label="Peak", start="18:00", end="22:00", adjust_inr_per_kwh=D(1))])
    period = await service._meter_period(SimpleNamespace(household_id="h"), tod, date(2026, 10, 1), date(2026, 11, 9))
    assert period.days == 40 and period.days_with_data == 38
    assert energy.ranges[0] == (date(2026, 10, 1), date(2026, 10, 31))  # ranges are chunked at 31 days
    assert period.import_kwh == D(200)  # 38 x 5 scaled to 40 days
    peak = next(b.name for b in tod.tod_bands if b.start == "18:00")
    assert period.import_by_band[peak] == D(200)


def test_meter_profile_needs_a_week_of_complete_days():
    days = [_day(date(2026, 10, i)) for i in range(1, 7)]
    assert meter_profile(days, []) is None
    days.append(_day(date(2026, 10, 7)))
    monthly, shape = meter_profile(days + [_day(date(2026, 10, 8), partial=True, load=99)], [[1.0] * 24])
    assert monthly == D(300) and shape is not None and len(shape) == 24


# --------------------------------------------------------------------------- bill check API


async def test_bill_check_api_reads_the_bill_and_says_when_meter_data_is_short(client, storage_dir):
    headers = await auth_headers(client, "billcheck@example.com")
    home = await complete_hybrid_onboarding(client, headers)
    up = await client.post("/knowledge/documents", headers=headers,
                           data={"doc_type": "electricity_bill", "title": "Oct bill", "household_id": home},
                           files={"file": ("oct.txt", BILL_TEXT.encode(), "text/plain")})
    assert up.status_code == 201, up.text
    assert up.json()["bill"]["amount_inr"] == 1920.0  # the payable amount, not last month's paid amount
    doc_id = up.json()["id"]
    resp = await client.get(f"/bills/{doc_id}/check", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "not_enough_data" and body["bill_amount_inr"] == 1920.0
    assert body["period_from"] == "2026-10-01" and body["days_with_data"] == 0

    other = await auth_headers(client, "billcheck-other@example.com")
    assert (await client.get(f"/bills/{doc_id}/check", headers=other)).status_code == 404

    warranty = await client.post("/knowledge/documents", headers=headers,
                                 data={"doc_type": "installation_warranty", "title": "Panel warranty"},
                                 files={"file": ("w.txt", b"Panel warranty: 25 years linear performance.", "text/plain")})
    assert warranty.status_code == 201, warranty.text
    assert (await client.get(f"/bills/{warranty.json()['id']}/check", headers=headers)).status_code == 400
