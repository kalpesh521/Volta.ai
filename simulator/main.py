"""
Suryaa real-time solar-home telemetry generator.

Run from the repository root:

    python -m simulator.main

Or from this package directory after installing requirements.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from simulator.config import (
    SCENARIOS,
    WEATHER_MODES,
    SimulatorConfig,
    apply_scenario,
)
from simulator.telemetry_generator import TelemetryGenerator

logger = logging.getLogger("suryaa")


def parse_start_time(value: str | None, timezone: str) -> datetime:
    tz = ZoneInfo(timezone)
    if not value:
        return datetime.now(tz=tz)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Suryaa standalone solar-home telemetry simulator",
    )
    parser.add_argument("--interval-seconds", type=int, help="Simulated seconds per reading")
    parser.add_argument(
        "--speed",
        type=float,
        help="Wall-clock speed multiplier (60 = one minute of sim time per second). 0 = as fast as possible.",
    )
    parser.add_argument("--household-id", type=str)
    parser.add_argument("--solar-capacity-kwp", type=float)
    parser.add_argument("--battery-capacity-kwh", type=float)
    parser.add_argument("--start-time", type=str, help="ISO-8601 local or offset datetime")
    parser.add_argument("--scenario", choices=SCENARIOS)
    parser.add_argument("--output-file", type=str)
    parser.add_argument("--weather-mode", choices=WEATHER_MODES)
    parser.add_argument(
        "--ticks",
        type=int,
        default=0,
        help="Stop after N readings (0 = run until Ctrl+C)",
    )
    parser.add_argument(
        "--days",
        type=float,
        help="Backfill N simulated days from --start-time (sets --ticks; default speed 0)",
    )
    parser.add_argument(
        "--fresh-state",
        action="store_true",
        help="Ignore saved counters / battery state and start from config values",
    )
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON to stdout")
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Serve the live HTML dashboard at http://127.0.0.1:8765",
    )
    parser.add_argument("--dashboard-port", type=int, default=8765)
    parser.add_argument("--dashboard-host", type=str, default="127.0.0.1")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Do not print every telemetry JSON line to stdout",
    )
    parser.add_argument(
        "--location",
        type=str,
        help="Place name for Open-Meteo geocoding, e.g. 'Pune' or 'Mumbai, India'",
    )
    parser.add_argument("--country-code", type=str, help="ISO country filter, e.g. IN")
    parser.add_argument(
        "--no-geocode",
        action="store_true",
        help="Skip Open-Meteo geocoding and use LATITUDE/LONGITUDE from config",
    )
    parser.add_argument(
        "--ingest-url",
        type=str,
        help="FastAPI base URL or full /energy/ingest URL (e.g. http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--ingest-token",
        type=str,
        help="Shared secret sent as X-Ingest-Token (must match backend INGEST_TOKEN)",
    )
    parser.add_argument(
        "--rabbitmq-url",
        type=str,
        help="AMQP URL, e.g. amqp://volta:volta@localhost:5672/volta (empty = disabled)",
    )
    parser.add_argument(
        "--from-onboarding",
        action="store_true",
        help="Load solar/battery/grid/devices from completed onboarding "
        "(all homes, or one --household-id)",
    )
    parser.add_argument(
        "--api-url",
        type=str,
        help="Backend base URL for onboarding profiles (default: --ingest-url, then :8000/:8001)",
    )
    return parser


def apply_cli_overrides(config: SimulatorConfig, args: argparse.Namespace) -> SimulatorConfig:
    updates: dict = {}
    if args.dashboard:
        # Live dashboard: one reading per real second at the current clock,
        # unless the user overrides interval/speed.
        if args.interval_seconds is None:
            updates["simulation_interval_seconds"] = 1
        if args.speed is None:
            updates["speed"] = 1.0
    if args.interval_seconds is not None:
        updates["simulation_interval_seconds"] = args.interval_seconds
    if args.speed is not None:
        updates["speed"] = args.speed
    if args.household_id:
        updates["household_id"] = args.household_id
    if args.solar_capacity_kwp is not None:
        updates["solar_capacity_kwp"] = args.solar_capacity_kwp
    if args.battery_capacity_kwh is not None:
        updates["battery_capacity_kwh"] = args.battery_capacity_kwh
        # Same convention as the backend profile: 95 % usable window, reserve
        # applied once through battery_minimum_soc_percent.
        updates["battery_usable_capacity_kwh"] = args.battery_capacity_kwh * 0.95
    if args.scenario:
        updates["scenario"] = args.scenario
    if args.output_file:
        updates["output_file"] = args.output_file
    if args.weather_mode:
        updates["weather_mode"] = args.weather_mode
    if args.location:
        updates["location_name"] = args.location
        updates["geocode_on_start"] = True
    if args.country_code:
        updates["location_country_code"] = args.country_code
    if args.no_geocode:
        updates["geocode_on_start"] = False
    if args.ingest_url:
        updates["ingest_url"] = args.ingest_url
    if args.ingest_token:
        updates["ingest_token"] = args.ingest_token
    if args.rabbitmq_url:
        updates["rabbitmq_url"] = args.rabbitmq_url
    if args.from_onboarding:
        updates["from_onboarding"] = True
    if args.api_url:
        updates["backend_url"] = args.api_url
    if getattr(args, "days", None) and args.speed is None:
        updates["speed"] = 0.0
    merged = config.model_copy(update=updates)
    return apply_scenario(merged, merged.scenario)


def _candidate_api_urls(config: SimulatorConfig) -> list[str]:
    from simulator.clients.profile import resolve_api_base

    urls: list[str] = []
    for raw in (
        config.backend_url,
        config.ingest_url,
        "http://127.0.0.1:8000",
        "http://127.0.0.1:8001",
    ):
        cleaned = (raw or "").strip()
        if not cleaned:
            continue
        base = resolve_api_base(cleaned)
        if base not in urls:
            urls.append(base)
    return urls


def _ingest_token(config: SimulatorConfig) -> str:
    return (
        config.ingest_token.strip()
        or os.environ.get("INGEST_TOKEN", "").strip()
        or "dev-ingest-token"
    )


async def load_onboarding_configs(
    config: SimulatorConfig,
    *,
    household_from_cli: bool,
    log: bool = True,
) -> list[SimulatorConfig]:
    """
    When publishing ticks (or --from-onboarding), pull completed homes from
    the API so GET /energy/me/live works with a login token only.

    --household-id  → that home only
    otherwise        → every completed home
    """
    publishing = bool(config.rabbitmq_url.strip() or config.ingest_url.strip())
    if not config.from_onboarding and not publishing:
        return [config]

    from simulator.clients.profile import ProfileClient
    from simulator.profile import apply_onboarding_profile

    token = _ingest_token(config)
    last_error: Exception | None = None
    profiles: list[dict] = []
    used_base = ""
    for base in _candidate_api_urls(config):
        client = ProfileClient(base, token)
        try:
            if household_from_cli:
                profiles = [await client.fetch(config.household_id)]
            else:
                profiles = await client.fetch_all()
            used_base = base
            break
        except Exception as exc:
            last_error = exc
            logger.warning("onboarding profiles unavailable at %s: %s", base, exc)
        finally:
            await client.aclose()

    if not profiles:
        if config.from_onboarding and last_error is not None:
            raise SystemExit(f"failed to load onboarding profiles: {last_error}") from last_error
        if last_error is not None:
            logger.warning("continuing with CLI household_id=%s", config.household_id)
        return [config]

    configs = [apply_onboarding_profile(config, profile) for profile in profiles]
    if log:
        logger.info(
            "Loaded %s onboarding profile(s) from %s",
            len(profiles),
            used_base,
        )
        for item in configs:
            logger.info(
                "Onboarding profile household=%s solar_kwp=%s inverter_kw=%s "
                "battery_kwh=%s devices=%s",
                item.household_id,
                item.solar_capacity_kwp,
                item.inverter_capacity_kw,
                item.battery_capacity_kwh,
                len(item.device_catalog()),
            )
    return configs


async def prepare_home_config(item: SimulatorConfig):
    from simulator.dashboard import location_state
    from simulator.clients.geocoding import GeocodingClient, apply_location

    if item.geocode_on_start:
        location = await GeocodingClient(item).resolve(item.location_name)
        item = apply_location(item, location)
        location_state.current_location = location
        logger.info("Home location %s: %s", item.household_id, location.label())
    else:
        location_state.current_location = GeocodingClient(item).from_config()
    return item


async def add_new_homes(
    config: SimulatorConfig,
    generators: list,
    *,
    household_from_cli: bool,
    sim_ts: datetime,
) -> None:
    """Pick up homes completed after the simulator started (e.g. a new primary)."""
    from simulator.dashboard import location_state

    latest = await load_onboarding_configs(
        config, household_from_cli=household_from_cli, log=False
    )
    known = {generator.config.household_id for generator in generators}
    for item in latest:
        if item.household_id in known:
            continue
        item = await prepare_home_config(item)
        generator = TelemetryGenerator(item)
        await generator.warmup(sim_ts)
        generators.append(generator)
        logger.info("Started generator for new household=%s", item.household_id)
        location_state.active_generator = generator


async def _apply_device_commands(listener, generators: list[TelemetryGenerator], now: datetime) -> None:
    from simulator.clients.device_commands import command_deadline

    try:
        payloads = await listener.poll()
    except Exception:
        logger.exception("device command poll failed")
        return
    for payload in payloads:
        household_id = payload.get("household_id")
        device = payload.get("device")
        command = payload.get("command")
        if not household_id or not device or not command:
            continue
        until = command_deadline(payload, now)
        power = payload.get("power_kw")
        for generator in generators:
            if generator.config.household_id != household_id:
                continue
            applied = generator.devices.apply_command(
                device,
                command,
                until=until,
                power_kw=float(power) if power is not None else None,
            )
            logger.info(
                "device command household=%s device=%s command=%s applied=%s",
                household_id,
                device,
                command,
                applied,
            )


async def run(
    config: SimulatorConfig,
    start_time: datetime,
    ticks: int,
    pretty: bool,
    quiet: bool = False,
    dashboard: bool = False,
    dashboard_host: str = "127.0.0.1",
    dashboard_port: int = 8765,
    live_clock: bool = True,
    household_from_cli: bool = False,
    fresh_state: bool = False,
) -> None:
    from simulator.dashboard import location_state

    configs = await load_onboarding_configs(
        config, household_from_cli=household_from_cli
    )

    prepared: list[SimulatorConfig] = []
    for item in configs:
        prepared.append(await prepare_home_config(item))
    configs = prepared

    if dashboard:
        from simulator.dashboard.server import start_dashboard_server

        start_dashboard_server(dashboard_host, dashboard_port)
        logger.info(
            "Open the live dashboard: http://%s:%s/?source=backend&token=ACCESS_JWT",
            dashboard_host,
            dashboard_port,
        )

    generators = [TelemetryGenerator(item) for item in configs]
    # Saved state belongs to the live timeline; backfills start clean.
    persist = live_clock and config.persist_state
    if persist and not fresh_state:
        for generator in generators:
            if generator.load_state():
                logger.info("Resumed saved state for household=%s", generator.config.household_id)
    location_state.active_generator = generators[0]
    output_path = generators[0].open_output()
    tz = ZoneInfo(configs[0].timezone)
    ingest_client = None
    rabbitmq_publisher = None
    command_listener = None
    trace_ratio = config.trace_sample_ratio if config.trace_propagation_enabled else None
    if config.ingest_url.strip():
        from simulator.clients.ingest import IngestClient

        ingest_client = IngestClient(
            config.ingest_url,
            _ingest_token(config),
            trace_sample_ratio=trace_ratio,
        )
        logger.info("Publishing ticks over HTTP to %s", ingest_client.url)
    if config.rabbitmq_url.strip():
        from simulator.clients.rabbitmq import RabbitMQPublisher

        rabbitmq_publisher = RabbitMQPublisher(
            config.rabbitmq_url,
            exchange=config.rabbitmq_exchange,
            routing_key=config.rabbitmq_routing_key,
            timeout_seconds=config.rabbitmq_publish_timeout_seconds,
            trace_sample_ratio=trace_ratio,
        )
        logger.info(
            "Publishing ticks to RabbitMQ exchange=%s routing_key=%s",
            config.rabbitmq_exchange,
            config.rabbitmq_routing_key,
        )
        from simulator.clients.device_commands import DeviceCommandListener

        command_listener = DeviceCommandListener(
            config.rabbitmq_url,
            config.device_command_exchange,
            config.device_command_queue,
            config.device_command_routing_key,
        )
        logger.info(
            "Listening for device commands on queue=%s",
            config.device_command_queue,
        )
    logger.info("Writing JSONL to %s", output_path)
    logger.info(
        "households=%s scenario=%s weather=%s interval=%ss speed=%s live_clock=%s",
        ",".join(item.household_id for item in configs),
        config.scenario,
        config.weather_mode,
        config.simulation_interval_seconds,
        config.speed,
        live_clock,
    )

    first_ts = datetime.now(tz=tz) if live_clock else start_time
    sim_ts = first_ts
    count = 0
    last_profile_refresh = first_ts
    last_state_save = datetime.now(tz=tz)

    def save_states() -> None:
        if not persist:
            return
        for generator in generators:
            try:
                generator.save_state()
            except OSError as exc:
                logger.warning("could not save state for %s: %s", generator.config.household_id, exc)

    try:
        for generator in generators:
            await generator.warmup(first_ts)
        while not location_state.stop_requested.is_set() and (ticks <= 0 or count < ticks):
            tz = ZoneInfo(generators[0].config.timezone)
            if live_clock:
                sim_ts = datetime.now(tz=tz)
            if live_clock and (sim_ts - last_profile_refresh).total_seconds() >= 15:
                await add_new_homes(
                    config,
                    generators,
                    household_from_cli=household_from_cli,
                    sim_ts=sim_ts,
                )
                last_profile_refresh = sim_ts
            if command_listener is not None:
                await _apply_device_commands(command_listener, generators, sim_ts)
            for generator in generators:
                record = await generator.step(sim_ts)
                if ingest_client is not None:
                    await ingest_client.publish(record)
                if rabbitmq_publisher is not None:
                    await rabbitmq_publisher.publish(record)
                if not quiet:
                    if pretty:
                        print(json.dumps(record.model_dump(mode="json"), indent=2, ensure_ascii=False), flush=True)
                    else:
                        print(record.model_dump_json(), flush=True)
            count += 1
            if persist and (datetime.now(tz=tz) - last_state_save).total_seconds() >= 30:
                save_states()
                last_state_save = datetime.now(tz=tz)
            if ticks > 0 and count >= ticks:
                break
            if live_clock:
                interval = max(1, config.simulation_interval_seconds)
                next_tick = sim_ts.replace(microsecond=0) + timedelta(seconds=interval)
                delay = (next_tick - datetime.now(tz=tz)).total_seconds()
            else:
                sim_ts = sim_ts + timedelta(seconds=config.simulation_interval_seconds)
                delay = (
                    0.0
                    if config.speed <= 0
                    else config.simulation_interval_seconds / config.speed
                )
            if delay > 0:
                stopped = await asyncio.to_thread(location_state.stop_requested.wait, delay)
                if stopped:
                    break
    except asyncio.CancelledError:
        raise
    except KeyboardInterrupt:
        logger.info("Stopped by user after %s readings", count)
    finally:
        location_state.request_stop()
        save_states()
        for generator in generators:
            generator.close_output()
        if ingest_client is not None:
            await ingest_client.aclose()
        if rabbitmq_publisher is not None:
            await rabbitmq_publisher.aclose()
        if command_listener is not None:
            await command_listener.aclose()
        if location_state.stop_requested.is_set():
            logger.info("Simulator stopped after %s readings", count)



def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = build_parser().parse_args(argv)
    config = apply_cli_overrides(SimulatorConfig(), args)
    start = parse_start_time(args.start_time, config.timezone)
    live_clock = args.start_time is None and not args.days
    ticks = args.ticks
    if args.days:
        if args.start_time is None:
            start = start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=args.days)
        ticks = max(1, int(args.days * 86400 / config.simulation_interval_seconds))
    try:
        asyncio.run(
            run(
                config,
                start,
                ticks,
                args.pretty,
                quiet=args.quiet or args.dashboard,
                dashboard=args.dashboard,
                dashboard_host=args.dashboard_host,
                dashboard_port=args.dashboard_port,
                live_clock=live_clock,
                household_from_cli=bool(args.household_id),
                fresh_state=args.fresh_state,
            )
        )
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
