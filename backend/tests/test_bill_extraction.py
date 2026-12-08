"""Regex extraction of fields from Indian electricity-bill text (pure, no DB)."""
from __future__ import annotations

from datetime import date

import pytest

from app.modules.knowledge.bills import BillFields, extract_bill_fields

MSEDCL = """\
MAHARASHTRA STATE ELECTRICITY DISTRIBUTION CO. LTD.
Consumer No : 170012345678          BU : 4637
Bill Date 05-11-2026                Due Date 20-11-2026
Billing Period 01-10-2026 To 31-10-2026
Tariff : 90/LT I Res 1-Phase
Sanctioned Load 3.00 KW             Connected Load 4.50 KW
Previous Reading 11890              Current Reading 12135
Units Consumed 245
Fixed Charges 128.00
Energy Charges 1,421.00
Electricity Duty 241.60
Amount of last bill paid Rs. 1,310.00
Net Amount Payable Rs. 1,920.00
Amount payable after due date 1,940.00
"""

BESCOM = """\
BANGALORE ELECTRICITY SUPPLY COMPANY LIMITED
Account ID: 1234567890
Bill Period: 01/10/2026 - 31/10/2026
Bill Date: 02/11/2026
Tariff: LT2A1    Meter No: 5501234
Sanctioned Load: 2 KW
Import Units 312
Export Units 198
Net Units 114
Fixed Charges 230.00
Energy Charges 662.00
Tax 9% 59.58
Net Amount Due: ₹ 951.58
"""

TPDDL = """\
TATA POWER-DDL
CA No. 60001234567
Bill issue date: 03 Nov 2026
From 01-Oct-2026 To 31-Oct-2026
Tariff Category: Domestic
Sanctioned Load (KW): 4
Billed Units (kWh): 410
Fixed/Demand Charge (Rs.) 500.00
Elec. Duty @ 5% 112.40
Total Amount Payable (Rs.) : 3,412.00
"""


def test_msedcl_residential_bill():
    fields = extract_bill_fields(MSEDCL)
    assert fields == BillFields(
        units_kwh=245,
        tariff_category="90/LT I Res 1-Phase",
        sanctioned_load_kw=3.0,
        amount_inr=1920.0,
        billing_period_from=date(2026, 10, 1),
        billing_period_to=date(2026, 10, 31),
        bill_date=date(2026, 11, 5),
        fixed_charge_inr=128.0,
        electricity_duty_inr=241.6,
    )
    assert fields.any_found


def test_bescom_net_metering_bill():
    fields = extract_bill_fields(BESCOM)
    assert fields.billing_period_from == date(2026, 10, 1)
    assert fields.billing_period_to == date(2026, 10, 31)
    assert fields.bill_date == date(2026, 11, 2)
    assert fields.tariff_category == "LT2A1"
    assert fields.sanctioned_load_kw == 2
    assert (fields.import_units_kwh, fields.export_units_kwh, fields.net_units_kwh) == (312, 198, 114)
    assert fields.units_kwh == 114  # billed = net, never the import or export figure
    assert fields.fixed_charge_inr == 230.0
    assert fields.amount_inr == 951.58


def test_tpddl_bill_with_labels_carrying_units_in_brackets():
    fields = extract_bill_fields(TPDDL)
    assert fields.bill_date == date(2026, 11, 3)
    assert (fields.billing_period_from, fields.billing_period_to) == (date(2026, 10, 1), date(2026, 10, 31))
    assert fields.tariff_category == "Domestic"
    assert fields.sanctioned_load_kw == 4
    assert fields.units_kwh == 410
    assert fields.fixed_charge_inr == 500.0
    assert fields.electricity_duty_inr == 112.4
    assert fields.amount_inr == 3412.0


# ---------------------------------------------------------------- amount


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Net Amount Payable Rs. 1,920.00", 1920.0),
        ("Net Amount Due: ₹ 1,23,456.50", 123456.5),
        ("Amount payable - INR 2,450", 2450.0),
        ("Bill Amount Rupees 999.5", 999.5),
        ("Net Payable (Rs.) : 1,920.00", 1920.0),
        ("Net Amount Payable\nRs. 1,920.00", 1920.0),
        ("Total Amount Payable\n  3,412.00", 3412.0),
        ("Amount payable before due date 1,920.00", 1920.0),
    ],
)
def test_amount_formats(text, expected):
    assert extract_bill_fields(text).amount_inr == expected


def test_net_payable_beats_an_earlier_bill_amount_and_amount_payable():
    text = "Current Bill Amount 1,500.00\nAmount payable 1,700.00\nNet Amount Payable 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_total_amount_payable_beats_amount_due():
    text = "Amount due 1,500.00\nTotal Amount Payable 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_total_amount_due_beats_amount_payable():
    text = "Amount payable 1,500.00\nTotal Amount Due 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_amount_payable_beats_bill_amount():
    text = "Bill Amount 1,500.00\nAmount Payable 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_bill_amount_beats_total_amount():
    text = "Total Amount 1,500.00\nBill Amount 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_previous_and_arrears_amounts_are_skipped_within_a_tier():
    text = "Previous Bill Amount 1,310.00\nArrears amount due 420.00\nBill Amount 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_paid_amount_in_the_same_row_does_not_poison_the_next_column():
    text = "Amount of last bill paid Rs. 1,310.00    Net Amount Payable Rs. 1,920.00\n"
    assert extract_bill_fields(text).amount_inr == 1920.0


def test_after_due_date_amount_is_only_a_fallback():
    assert extract_bill_fields("Amount payable after due date 1,940.00").amount_inr == 1940.0
    assert extract_bill_fields("Amount payable 1,920.00\nAmount payable after due date 1,940.00").amount_inr == 1920.0


def test_paid_or_previous_only_text_gives_no_amount():
    # Decision: a bill that only shows what was paid last time has no amount;
    # we store null rather than the paid figure.
    text = "Amount of last bill paid Rs. 1,310.00\nPrevious amount 1,250.00\nAmount paid 1,310.00\n"
    assert extract_bill_fields(text).amount_inr is None


def test_amount_never_reads_a_date_as_money():
    assert extract_bill_fields("Amount payable 05.11.2026").amount_inr is None


# ---------------------------------------------------------------- dates


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("Billing Period: 01-10-2026 to 31-10-2026", date(2026, 10, 1), date(2026, 10, 31)),
        ("Bill period 01/09/2026 - 31/10/2026", date(2026, 9, 1), date(2026, 10, 31)),
        ("From 01-Oct-2026 To 31-Oct-2026", date(2026, 10, 1), date(2026, 10, 31)),
        ("Billing period 1 Sep 26 to 30 Sep 26", date(2026, 9, 1), date(2026, 9, 30)),
        ("Period of bill: 01.10.26 - 31.10.26", date(2026, 10, 1), date(2026, 10, 31)),
        ("Reading date\nPrevious 01.10.2026    Current 31.10.2026", date(2026, 10, 1), date(2026, 10, 31)),
    ],
)
def test_billing_period_formats(text, start, end):
    fields = extract_bill_fields(text)
    assert (fields.billing_period_from, fields.billing_period_to) == (start, end)


def test_dates_are_day_first():
    fields = extract_bill_fields("Bill Date 05-11-2026")
    assert fields.bill_date == date(2026, 11, 5)


@pytest.mark.parametrize("label", ["Bill Date", "Date of bill", "Bill issue date", "Bill Dt."])
def test_bill_date_labels(label):
    assert extract_bill_fields(f"{label}: 05/11/2026").bill_date == date(2026, 11, 5)


def test_impossible_dates_are_dropped():
    fields = extract_bill_fields("Bill Date 31-02-2026\nBilling Period 01-13-2026 to 31-10-2026")
    assert fields.bill_date is None
    assert fields.billing_period_from is None and fields.billing_period_to is None
    assert fields.any_found is False


def test_reversed_period_is_dropped():
    fields = extract_bill_fields("Billing Period 31-10-2026 To 01-10-2026")
    assert (fields.billing_period_from, fields.billing_period_to) == (None, None)


def test_explicit_period_wins_over_reading_dates():
    text = "Billing Period 01-10-2026 To 31-10-2026\nPrevious reading date 28-09-2026\nCurrent reading date 30-10-2026"
    fields = extract_bill_fields(text)
    assert (fields.billing_period_from, fields.billing_period_to) == (date(2026, 10, 1), date(2026, 10, 31))


# ---------------------------------------------------------------- units


def test_billed_units_beat_net_and_consumed():
    text = "Units Consumed 300\nNet Units 120\nUnits Billed 130\n"
    assert extract_bill_fields(text).units_kwh == 130


def test_net_units_beat_consumed():
    text = "Units Consumed 300\nNet Units 120\n"
    assert extract_bill_fields(text).units_kwh == 120


def test_consumption_beats_bare_kwh():
    text = "Solar estimate 900 kWh\nConsumption (kWh) 245\n"
    assert extract_bill_fields(text).units_kwh == 245


def test_meter_readings_are_not_consumption():
    text = "Current Reading 12345 kWh\nPrevious Reading 12100 kWh\n"
    assert extract_bill_fields(text).units_kwh is None


def test_bare_kwh_is_the_last_resort():
    assert extract_bill_fields("You used 245 kWh this month").units_kwh == 245


def test_import_export_label_variants():
    fields = extract_bill_fields("Imp. Units: 400\nExp. Units: 150\nNet billed units 250\n")
    assert (fields.import_units_kwh, fields.export_units_kwh, fields.net_units_kwh) == (400, 150, 250)
    assert fields.units_kwh == 250
    fields = extract_bill_fields("Units imported 400\nUnits exported 150\n")
    assert (fields.import_units_kwh, fields.export_units_kwh) == (400, 150)
    assert fields.units_kwh is None  # import alone is not what was billed


# ---------------------------------------------------------------- load, charges


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sanctioned load: 5 kW", 5.0),
        ("Sanctioned Load 5.0 kVA", 5.0),
        ("Contract Demand 7 KVA", 7.0),
        ("Connected load: 4.5 KW", 4.5),
        ("Sanctioned Load 3 KW   Connected Load 6 KW", 3.0),
    ],
)
def test_load(text, expected):
    assert extract_bill_fields(text).sanctioned_load_kw == expected


def test_sanctioned_load_beats_an_earlier_connected_load():
    assert extract_bill_fields("Connected Load 6 KW\nSanctioned Load 3 KW").sanctioned_load_kw == 3.0


def test_fixed_charge_and_duty_with_commas():
    fields = extract_bill_fields("Fixed Charges 1,128.00\nElectricity Duty (16%) 1,241.60\n")
    assert fields.fixed_charge_inr == 1128.0
    assert fields.electricity_duty_inr == 1241.6


# ---------------------------------------------------------------- tariff


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Tariff Category: LT-I(B) Residential\n", "LT-I(B) Residential"),
        ("Tariff: LT 1 B    Sanctioned Load 3 KW", "LT 1 B"),
        ("Tariff : LT-2(a) Meter No 12345", "LT-2(a)"),
        ("Tariff code: LT-1 Domestic Consumer No 99", "LT-1 Domestic"),
        ("Consumer Category: Residential\n", "Residential"),
        ("Tariff: LT-1 Domestic Residential Single Phase Urban Supply Area", "LT-1 Domestic Residential"),
    ],
)
def test_tariff_is_a_short_token(text, expected):
    assert extract_bill_fields(text).tariff_category == expected


@pytest.mark.parametrize(
    "text",
    [
        "Tariff Category: Category\n",
        "Tariff revised as per the commission order\n",
        "Tariff: N/A\n",
    ],
)
def test_junk_tariff_is_dropped(text):
    assert extract_bill_fields(text).tariff_category is None


# ---------------------------------------------------------------- empty


def test_no_numbers_means_nothing_found():
    fields = extract_bill_fields("no numbers here")
    assert fields.any_found is False
    assert fields == BillFields(None, None, None, None)
