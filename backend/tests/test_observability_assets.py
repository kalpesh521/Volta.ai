"""
The cost and quality dashboard, the Prometheus rules and the compose profiles that run them (tracker 5.4c).

There is no Prometheus or Grafana in the test run, so these tests check what can be checked without them: the files parse, the
dashboard and rules only use metrics the code really exports, every recording rule a panel or alert uses exists, the compose
profiles keep all of it off by default with pinned images, and the price table is validated like any other setting.
"""
from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest
import yaml
from prometheus_client import REGISTRY

from app.agents_platform.online.pricing import parse_price_table, publish_prices
from app.agents_platform.platform import build_platform
from app.ai.config import AISettings
from app.core.metrics import LLM_PRICE

for _module in ("app.core.metrics", "app.workers.ingest_metrics"):  # importing registers their metrics on the default registry
    importlib.import_module(_module)

ROOT = Path(__file__).resolve().parents[2]
OBS = ROOT / "deploy" / "observability"
DASHBOARD = OBS / "grafana" / "dashboards" / "volta-cost-quality.json"


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def rule_files() -> list[Path]:
    return sorted((OBS / "rules").glob("*.yml"))


def all_rules() -> list[dict]:
    return [rule for f in rule_files() for group in load_yaml(f)["groups"] for rule in group["rules"]]


def dashboard() -> dict:
    return json.loads(DASHBOARD.read_text(encoding="utf-8"))


def panel_exprs() -> list[str]:
    return [t["expr"] for p in dashboard()["panels"] for t in p.get("targets", [])]


def exported_metric_names() -> set[str]:
    """Every sample name the code can expose, including labelled metrics that have no child yet."""
    names: set[str] = set()
    for family in REGISTRY.collect():
        suffixes = {
            "counter": ("_total",),
            "gauge": ("",),
            "histogram": ("_bucket", "_sum", "_count"),
            "summary": ("_sum", "_count"),
        }.get(family.type, ("",))
        names.update(family.name + s for s in suffixes)
    return {n for n in names if n.startswith("volta_")}


METRIC = re.compile(r"\bvolta_[a-z0-9_]+")
RECORDED = re.compile(r"\bvolta:[a-z0-9_:]+")


# --- the files parse ------------------------------------------------------------------------------


def test_the_dashboard_is_valid_json_with_what_grafana_needs():
    d = dashboard()
    assert d["uid"] == "volta-cost-quality" and d["title"] and d["schemaVersion"] >= 36
    ids = [p["id"] for p in d["panels"]]
    assert len(ids) == len(set(ids)), "panel ids must be unique"
    assert len([p for p in d["panels"] if p["type"] != "row"]) >= 15
    for p in d["panels"]:
        grid = p["gridPos"]
        assert 0 <= grid["x"] and grid["x"] + grid["w"] <= 24 and grid["h"] >= 1


def test_every_panel_queries_the_provisioned_datasource_and_has_a_query():
    provisioned = load_yaml(OBS / "grafana" / "provisioning" / "datasources" / "prometheus.yml")["datasources"][0]
    for p in dashboard()["panels"]:
        if p["type"] == "row":
            continue
        assert p["datasource"]["uid"] == provisioned["uid"] and p["title"]
        assert p["targets"], p["title"]
        for t in p["targets"]:
            assert t["datasource"]["uid"] == provisioned["uid"] and t["expr"].strip()


def test_the_dashboard_covers_what_the_plan_asks_for():
    text = " ".join(panel_exprs() + [p["title"] for p in dashboard()["panels"]]).lower()
    for needle in (
        "volta:llm_tokens",  # tokens by model and direction
        "volta:llm_cost_usd_per_hour",  # a cost estimate
        "volta:assistant_requests",  # requests by route and path
        "volta:assistant_latency_seconds:p50", "volta:assistant_latency_seconds:p95",
        "volta:grounding_failure_ratio", "volta:budget_degraded_ratio",
        "volta:judge_score", "volta_judge_samples_total",
        "volta:ingest_queue_depth", "volta:ambient_failure_ratio",
        "volta_prompt_arm_requests_total",
    ):
        assert needle in text, needle


@pytest.mark.parametrize("path", [OBS / "prometheus.yml", *rule_files(), *sorted((OBS / "grafana" / "provisioning").rglob("*.yml"))])
def test_every_yaml_file_parses(path):
    assert isinstance(load_yaml(path), dict)


def test_prometheus_loads_the_rules_and_scrapes_the_api_and_every_worker():
    config = load_yaml(OBS / "prometheus.yml")
    assert config["rule_files"] == ["/etc/prometheus/rules/*.yml"]
    jobs = {j["job_name"] for j in config["scrape_configs"]}
    assert {"api", "ingest-worker", "device-worker", "outbox-relay", "automation-worker", "ambient", "judge-sampler"} <= jobs


# --- rules ----------------------------------------------------------------------------------------


def test_every_rule_is_well_formed():
    rules = all_rules()
    recorded = [r["record"] for r in rules if "record" in r]
    alerts = [r["alert"] for r in rules if "alert" in r]
    assert len(recorded) == len(set(recorded)) and len(alerts) == len(set(alerts)) and recorded and alerts
    assert all(name.startswith("volta:") for name in recorded)
    for r in rules:
        assert r["expr"].strip()
        expr = r["expr"]
        for open_, close in ("()", "[]", "{}"):
            assert expr.count(open_) == expr.count(close), (r, open_)
    for r in (r for r in rules if "alert" in r):
        assert r["labels"]["severity"] in {"page", "warning", "info"} and r["annotations"]["summary"].strip()


def test_alerts_use_the_thresholds_the_observability_doc_names():
    by_name = {r["alert"]: r for r in all_rules() if "alert" in r}
    assert "> 5" in by_name["AssistantLatencyP95High"]["expr"] and by_name["AssistantLatencyP95High"]["for"] == "15m"
    assert "> 0.01" in by_name["GroundingFailureRateHigh"]["expr"] and by_name["GroundingFailureRateHigh"]["for"] == "30m"
    assert "> 120" in by_name["IngestEffectiveLagHigh"]["expr"]


def test_the_dashboard_and_rules_use_only_metrics_the_code_exports():
    exported = exported_metric_names()
    used = set()
    for expr in [r["expr"] for r in all_rules()] + panel_exprs():
        used.update(METRIC.findall(expr))
    missing = sorted(used - exported)
    assert not missing, f"queried but never exported: {missing}"
    assert {
        "volta_llm_tokens_total", "volta_llm_price_usd_per_million_tokens", "volta_judge_score_sum",
        "volta_supervisor_requests_total", "volta_ingest_queue_depth", "volta_ambient_runs_total",
    } <= used


def test_every_recording_rule_a_panel_or_alert_uses_is_defined():
    defined = {r["record"] for r in all_rules() if "record" in r}
    used = set()
    for expr in [r["expr"] for r in all_rules()] + panel_exprs():
        used.update(RECORDED.findall(expr))
    assert used <= defined, sorted(used - defined)
    assert defined - used == set(), "a recording rule nothing uses is dead weight"


# --- compose --------------------------------------------------------------------------------------


def compose() -> dict:
    return load_yaml(ROOT / "docker-compose.yml")


def test_observability_and_the_judge_worker_are_off_unless_their_profile_is_chosen():
    services = compose()["services"]
    assert services["prometheus"]["profiles"] == ["observability"] and services["grafana"]["profiles"] == ["observability"]
    assert services["judge-sampler"]["profiles"] == ["judge"]
    default = {name for name, s in services.items() if not s.get("profiles")}
    assert not default & {"prometheus", "grafana", "judge-sampler"}


def test_the_images_are_pinned_to_a_version_not_latest():
    services = compose()["services"]
    for name in ("prometheus", "grafana"):
        repo, _, tag = services[name]["image"].partition(":")
        assert tag and tag != "latest" and re.fullmatch(r"v?\d+\.\d+\.\d+", tag), services[name]["image"]


def test_every_file_compose_mounts_for_observability_exists():
    services = compose()["services"]
    for name in ("prometheus", "grafana"):
        for volume in services[name]["volumes"]:
            source = volume.split(":")[0]
            if source.startswith("./"):
                assert (ROOT / source).exists(), source


def test_the_judge_worker_cannot_restart_forever_and_runs_one_replica():
    judge = compose()["services"]["judge-sampler"]
    assert judge["restart"] == "on-failure:3" and judge["deploy"]["replicas"] == 1
    assert judge["command"] == ["python", "-m", "app.workers.judge_sampler"]


def test_ports_are_published_on_localhost_only():
    services = compose()["services"]
    for name in ("prometheus", "grafana"):
        assert all(p.startswith("127.0.0.1:") for p in services[name]["ports"])


# --- the price table ------------------------------------------------------------------------------


def test_a_valid_price_table_is_parsed_and_published_as_a_gauge():
    raw = json.dumps({"model-a": {"input": 0.5, "output": 2}, "model-b": {"input": 0, "output": 0}})
    table = parse_price_table(raw)
    assert (table["model-a"].input, table["model-a"].output) == (0.5, 2.0) and table["model-b"].output == 0.0
    publish_prices(AISettings(_env_file=None, AI_LLM_PRICES_USD_PER_MILLION=raw))
    assert LLM_PRICE.labels(model="model-a", direction="output")._value.get() == 2.0
    assert LLM_PRICE.labels(model="model-a", direction="input")._value.get() == 0.5


def test_no_prices_ship_with_the_code():
    assert AISettings(_env_file=None).AI_LLM_PRICES_USD_PER_MILLION == ""
    assert parse_price_table("") == {} and parse_price_table("  ") == {}


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "[]",
        '{"m": 1}',
        '{"m": {"input": 1}}',
        '{"m": {"input": 1, "output": 2, "cached": 3}}',
        '{"m": {"input": -1, "output": 2}}',
        '{"m": {"input": "1", "output": 2}}',
        '{"m": {"input": true, "output": 2}}',
    ],
)
def test_a_malformed_price_table_is_an_error(bad):
    with pytest.raises(ValueError):
        parse_price_table(bad)


def test_a_malformed_price_table_stops_platform_startup():
    with pytest.raises(ValueError, match="AI_LLM_PRICES_USD_PER_MILLION"):
        build_platform(AISettings(_env_file=None, AI_LLM_PRICES_USD_PER_MILLION="not json"))


def test_the_env_example_documents_every_new_setting_and_says_prices_are_unverified():
    text = (ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    for name in (
        "AI_BUDGET_RESERVE_TOKENS", "AI_TENANT_MONTHLY_TOKENS_FREE", "AI_TENANT_MONTHLY_TOKENS_PLUS", "AI_TENANT_BUDGET_TIMEZONE",
        "AI_JUDGE_SAMPLE_RATE", "AI_JUDGE_SAMPLE_QUEUE_MAX", "AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY", "AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN",
        "AI_JUDGE_SAMPLE_LOG_PATH", "AI_JUDGE_SAMPLE_LOG_TEXT", "AI_CANARY_PROMPT_VERSION", "AI_CANARY_FRACTION",
        "AI_CANARY_MIN_SAMPLES", "AI_CANARY_Z", "AI_CANARY_MIN_EFFECT", "AI_LLM_PRICES_USD_PER_MILLION",
        "AI_REDTEAM_DEFAULT_FLOOR", "AI_REDTEAM_FLOORS",
    ):
        assert re.search(rf"^#?\s*{name}=", text, re.MULTILINE), name
    assert "unverified" in text.lower()
