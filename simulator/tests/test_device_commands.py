"""A virtual command changes the next tick's device power and home load, and every command is acknowledged."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from simulator.clients.device_commands import DeviceCommandListener, command_deadline
from simulator.engines.device import DeviceEngine, device_power_kw
from simulator.engines.load import LoadGenerator
from simulator.main import _apply_device_commands, _observe_and_publish_results
from simulator.telemetry_generator import TelemetryGenerator
from simulator.tests.test_simulator import _cfg, _weather

TZ = ZoneInfo("Asia/Kolkata")


def test_water_heater_command_raises_the_next_tick_load():
    load = LoadGenerator(_cfg())
    noon = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    weather = _weather(noon)
    before_kw, before = load.generate(noon, weather)
    heater = next(item for item in before if item.device_type == "water_heater")
    assert heater.current_power_kw < 0.05

    assert load.device_engine.apply_command(
        "water_heater",
        "on",
        until=noon + timedelta(minutes=30),
        power_kw=2.0,
    )
    after_kw, after = load.generate(noon + timedelta(minutes=1), _weather(noon + timedelta(minutes=1)))
    forced = next(item for item in after if item.device_type == "water_heater")
    assert forced.current_state == "on"
    assert forced.current_power_kw == 2.0
    assert forced.operating_mode == "command_on"
    assert after_kw >= before_kw + 1.5


def test_command_expires_and_unknown_device_is_ignored():
    engine = LoadGenerator(_cfg()).device_engine
    start = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    assert engine.apply_command("not_a_device", "on") is False
    assert engine.apply_command("water_heater", "on", until=start + timedelta(minutes=5))
    weather = _weather(start)
    readings_on = engine.step(start + timedelta(minutes=1), weather)
    assert next(item for item in readings_on if item.device_type == "water_heater").operating_mode == "command_on"
    readings_off = engine.step(start + timedelta(minutes=6), weather)
    heater = next(item for item in readings_off if item.device_type == "water_heater")
    assert heater.operating_mode != "command_on"


def test_command_deadline_uses_duration():
    now = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    deadline = command_deadline({"duration_minutes": 30, "issued_at": now.isoformat()}, now)
    assert deadline == now + timedelta(minutes=30)
    assert command_deadline({}, now) is None


def test_set_level_runs_the_device_at_the_given_power_and_is_refused_without_one():
    load = LoadGenerator(_cfg())
    noon = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    assert load.device_engine.apply_command("water_heater", "set_level", until=noon + timedelta(minutes=30)) is False
    assert load.device_engine.apply_command("water_heater", "set_level", power_kw=0.0) is False, "a level that draws nothing is not a level"

    assert load.device_engine.apply_command("water_heater", "set_level", until=noon + timedelta(minutes=30), power_kw=1.2)
    _, readings = load.generate(noon + timedelta(minutes=1), _weather(noon + timedelta(minutes=1)))
    heater = next(item for item in readings if item.device_type == "water_heater")
    assert heater.current_state == "on" and heater.current_power_kw == 1.2 and heater.operating_mode == "command_on"


def test_set_level_never_draws_more_than_the_rating():
    load = LoadGenerator(_cfg())
    noon = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    assert load.device_engine.apply_command("water_heater", "set_level", power_kw=50.0)
    _, readings = load.generate(noon + timedelta(minutes=1), _weather(noon + timedelta(minutes=1)))
    heater = next(item for item in readings if item.device_type == "water_heater")
    assert heater.current_power_kw == 2.0, "capped at the catalogue rating (2 kW)"


# --- acknowledgements: the simulator reports what the device actually did -------------------------------------------

class FakeListener:
    def __init__(self, payloads):
        self.payloads, self.published = list(payloads), []

    async def poll(self, limit: int = 20):
        found, self.payloads = self.payloads, []
        return found

    async def publish_results(self, results):
        self.published.extend(results)
        return len(results)


def _command(**overrides):
    base = {"command_id": "c1", "household_id": "home_001", "device": "water_heater", "command": "on",
            "duration_minutes": 30, "power_kw": 2.0}
    return {**base, **overrides}


async def _tick(payloads, cfg=None):
    """One simulator tick: apply the commands, step the home, publish the acknowledgements."""
    generator = TelemetryGenerator(cfg or _cfg(household_id="home_001", weather_mode="fallback"))
    listener = FakeListener(payloads)
    noon = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)
    results = await _apply_device_commands(listener, [generator], noon)
    record = await generator.step(noon)
    await _observe_and_publish_results(listener, results, {generator.config.household_id: record})
    return listener.published, record


async def test_an_applied_command_is_acknowledged_with_the_draw_the_device_then_recorded():
    published, record = await _tick([_command()])
    assert len(published) == 1
    ack = published[0]
    assert ack["command_id"] == "c1" and ack["household_id"] == "home_001" and ack["device"] == "water_heater"
    assert ack["status"] == "applied" and ack["reason"] is None
    heater = next(item for item in record.devices if item["device_type"] == "water_heater")
    assert heater["operating_mode"] == "command_on"
    assert ack["power_kw"] == heater["current_power_kw"] == 2.0, "observed after the tick, not echoed from the command"
    assert datetime.fromisoformat(ack["applied_at"]).tzinfo is not None


async def test_an_off_command_reports_the_device_at_zero():
    published, _ = await _tick([_command(command="off", power_kw=None)])
    assert published[0]["status"] == "applied" and published[0]["power_kw"] == 0.0


async def test_an_unknown_device_is_rejected_with_its_reason_and_nothing_changes():
    published, record = await _tick([_command(device="sauna")])
    assert published == [{**published[0], "status": "rejected", "reason": "unknown_device", "power_kw": None}]
    assert all(item["operating_mode"] != "command_on" for item in record.devices)


async def test_a_non_controllable_device_is_rejected():
    published, _ = await _tick([_command(device="refrigerator", command="off", power_kw=None)])
    assert (published[0]["status"], published[0]["reason"]) == ("rejected", "not_controllable")


async def test_a_load_above_the_inverter_capacity_is_rejected():
    cfg = _cfg(household_id="home_001", weather_mode="fallback", inverter_capacity_kw=1.0)
    published, record = await _tick([_command()], cfg)
    assert (published[0]["status"], published[0]["reason"]) == ("rejected", "exceeds_inverter_capacity")
    heater = next(item for item in record.devices if item["device_type"] == "water_heater")
    assert heater["operating_mode"] != "command_on"


async def test_switching_off_is_never_refused_for_the_inverter_limit():
    cfg = _cfg(household_id="home_001", weather_mode="fallback", inverter_capacity_kw=1.0)
    published, _ = await _tick([_command(command="off", power_kw=None)], cfg)
    assert published[0]["status"] == "applied"


async def test_a_command_for_a_home_this_simulator_does_not_run_fails_with_a_reason():
    published, _ = await _tick([_command(household_id="home_elsewhere")])
    assert (published[0]["status"], published[0]["reason"]) == ("failed", "home_not_simulated")


async def test_an_invalid_command_is_rejected_and_one_without_an_id_is_not_acknowledged():
    published, _ = await _tick([_command(command="explode"), {"household_id": "home_001", "device": "x"},
                                _command(command_id="c3", device=None)])
    assert [(p["command_id"], p["status"], p["reason"]) for p in published] == [
        ("c1", "rejected", "invalid_command"),
        ("c3", "rejected", "invalid_command"),
    ]


def test_device_power_reads_aliases_and_returns_none_for_a_missing_device():
    readings = [{"device_type": "geyser", "current_power_kw": 1.5}, {"device_type": "fridge", "current_power_kw": 0.1}]
    assert device_power_kw(readings, "water_heater") == 1.5
    assert device_power_kw(readings, "ev_charger") is None


def test_command_refusal_matches_apply_command():
    engine = DeviceEngine(_cfg())
    assert engine.command_refusal("water_heater", "set_level") == "invalid_command"
    assert engine.command_refusal("water_heater", "on", power_kw=2.0) is None
    assert engine.apply_command("water_heater", "on", power_kw=2.0)


class FakeExchange:
    def __init__(self, failures: int = 0):
        self.failures, self.messages = failures, []

    async def publish(self, message, routing_key):
        if self.failures:
            self.failures -= 1
            raise ConnectionError("broker down")
        self.messages.append((routing_key, json.loads(message.body), message.message_id))


async def test_results_go_out_on_the_result_routing_key_and_a_failed_send_is_retried_next_tick():
    listener = DeviceCommandListener("amqp://x", "device.commands", "simulator.device.commands", "device.command")
    exchange = FakeExchange(failures=1)

    async def ready():
        listener._exchange = exchange

    listener._ensure_queue = ready
    ack = {"command_id": "c1", "status": "applied"}
    assert await listener.publish_results([ack]) == 0, "the broker refused it"
    assert await listener.publish_results([]) == 1, "kept and sent on the next tick"
    assert exchange.messages == [("device.result", ack, "c1:result")]
    assert await listener.publish_results([]) == 0, "sent once only"


async def test_no_broker_url_publishes_nothing():
    listener = DeviceCommandListener("", "", "", "")
    assert await listener.publish_results([{"command_id": "c1"}]) == 0
