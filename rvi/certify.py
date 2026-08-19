from __future__ import annotations

import json
from pathlib import Path

KPI_KEYS = (
    "customers",
    "picks_units",
    "empty_handed_exits",
    "filled_exits",
    "abandoned_baskets_at_queue",
    "checkouts",
)

ZONE_MAPS = ("picks_by_zone", "ignore_by_zone")


def certify(observed: dict, truth: dict) -> dict:
    mismatches: list[str] = []
    ok = truth["kpis"]
    got = observed["kpis"]
    for key in KPI_KEYS:
        if int(got.get(key, -1)) != int(ok[key]):
            mismatches.append(f"KPI {key}: observed={got.get(key)} expected={ok[key]}")

    if int(got.get("stop_events", -1)) != int(ok["stop_events"]):
        mismatches.append(
            f"KPI stop_events: observed={got.get('stop_events')} expected={ok['stop_events']}"
        )

    for map_name in ZONE_MAPS:
        exp = {k: int(v) for k, v in truth[map_name].items()}
        obs = {k: int(v) for k, v in observed.get(map_name, {}).items() if int(v) > 0}
        if exp != obs:
            mismatches.append(f"{map_name}: observed={obs} expected={exp}")

    certified = not mismatches
    return {
        "certified": certified,
        "status": "CERTIFIED FOR MANAGEMENT" if certified else "FAILED — DO NOT CIRCULATE",
        "mismatches": mismatches,
        "expected_kpis": ok,
        "observed_kpis": {k: got.get(k) for k in list(KPI_KEYS) + ["stop_events"]},
    }


def assert_certified(observed: dict, truth: dict) -> dict:
    report = certify(observed, truth)
    if not report["certified"]:
        detail = "; ".join(report["mismatches"])
        raise AssertionError(f"Sample technique failed certification: {detail}")
    return report


def write_certification(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
