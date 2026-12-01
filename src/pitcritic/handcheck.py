"""Hand-check: OpenF1-derived numbers against Jolpica-F1 (a second, independent source).

Run with `uv run python -m pitcritic.handcheck`; writes results/hand_check.md. Jolpica responses are cached
under data/jolpica so the check is reproducible offline.
"""

import json
import time
from pathlib import Path

import requests

from pitcritic import openf1, webapi
from pitcritic.strategy import real_strategies

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "jolpica"
ROUNDS = {"Suzuka": (10006, 3), "Monza": (9912, 16), "Shanghai": (9998, 2)}


def jolpica(round_: int, kind: str) -> list[dict]:
    path = CACHE / f"2025_{round_}_{kind}.json"
    if not path.exists():
        for attempt in range(6):
            r = requests.get(f"https://api.jolpi.ca/ergast/f1/2025/{round_}/{kind}.json", params={"limit": 100}, timeout=60)
            if r.status_code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            r.raise_for_status()
            break
        race = r.json()["MRData"]["RaceTable"]["Races"][0]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(race["Results"] if kind == "results" else race["PitStops"]))
        time.sleep(1)
    return json.loads(path.read_text())


def picks(official_order: list[dict]) -> list[dict]:
    """Fixed rule, chosen before looking at errors: winner, the median finisher, the last lead-lap finisher."""
    ok = [d for d in official_order if not d["unsupported"]]
    chosen = [ok[0], ok[len(ok) // 2], ok[-1]]
    pen = next((d for d in official_order if d["penalised"]), None)
    return chosen + ([pen] if pen and pen not in chosen else [])


def rows() -> list[dict]:
    out = []
    for name, (key, rnd) in ROUNDS.items():
        detail = webapi.race_detail(key)
        results = {r["Driver"]["code"]: r for r in jolpica(rnd, "results")}
        pits = {}
        for p in jolpica(rnd, "pitstops"):
            pits.setdefault(p["driverId"], []).append(int(p["lap"]))
        ids = {r["Driver"]["code"]: r["Driver"]["driverId"] for r in results.values()}
        laps = {str(x["driver_number"]): [] for x in openf1.load(key, "laps")}
        for lap in openf1.load(key, "laps"):
            laps[str(lap["driver_number"])].append(lap)
        strategies = real_strategies(key)
        for d in picks(detail["drivers"]):
            code = d["acronym"]
            jt = results[code]["Time"]
            n_laps = sum(n for _, n in strategies[d["number"]])
            raw_sum = sum(lap["lap_duration"] for lap in laps[d["number"]] if lap["lap_number"] <= n_laps)
            jolpica_s = int(jt["millis"]) / 1000
            stops = [sum(n for _, n in strategies[d["number"]][: i + 1]) for i in range(len(strategies[d["number"]]) - 1)]
            out.append({
                "race": name, "driver": code, "position": int(results[code]["position"]),
                "openf1_official": d["official"], "jolpica_official": jolpica_s,
                "lap_sum": raw_sum, "pit_openf1": stops, "pit_jolpica": sorted(pits.get(ids[code], [])),
                "penalised": d["penalised"], "predicted": d.get("predicted"),
            })
    return out


def render(rs: list[dict]) -> str:
    lines = [
        "# Hand-check against an independent source (Jolpica-F1)",
        "",
        "Drivers per race are picked by a fixed rule: the winner, the median finisher, the last usable lead-lap finisher, and any",
        "driver with a time penalty. `Predicted` is the in-sample model total without the lap-1 penalty or safety-car correction.",
        "",
        "| Race | Driver | Pos | OpenF1 official (s) | Jolpica official (s) | diff (s) | Sum of raw laps (s) | lap sum - official (s) | Pit laps OpenF1 | Pit laps Jolpica | Model predicted (s) | predicted - official (s) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rs:
        jo = r["jolpica_official"]
        pred = f"{r['predicted']:.1f}" if r["predicted"] is not None else "n/a"
        err = f"{r['predicted'] - r['openf1_official']:+.1f}" if r["predicted"] is not None else "n/a"
        lines.append(
            f"| {r['race']} | {r['driver']} | {r['position']} | {r['openf1_official']:.3f} | {jo:.3f} | {r['openf1_official'] - jo:+.3f} | "
            f"{r['lap_sum']:.3f} | {r['lap_sum'] - r['openf1_official']:+.3f} | {r['pit_openf1']} | {r['pit_jolpica']} | {pred} | {err} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = render(rows())
    (ROOT / "results" / "hand_check.md").write_text(text)
    print(text)
