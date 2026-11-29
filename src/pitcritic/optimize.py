"""Dynamic-programming strategy optimizer and the brute-force oracle it is checked against."""

import itertools
from functools import cache

from pitcritic.model import Rules, Strategy, is_legal, simulate_race

INF = float("inf")


def dp_optimize(model, n_laps: int, rules: Rules) -> tuple[float, Strategy]:
    """Minimum total time and plan over state (laps done, compound, tyre age, used set, stops)."""
    comps = rules.compounds

    @cache
    def f(lap: int, ci: int, age: int, used: int, stops: int):
        if lap == n_laps:
            two = used.bit_count() >= 2
            ok = age >= rules.min_stint and (two or not rules.require_two_compounds)
            return (0.0, None) if ok else (INF, None)
        best = (INF, None)
        if rules.max_stint is None or age < rules.max_stint:
            cost = model.lap_time(lap + 1, comps[ci], age + 1) + f(lap + 1, ci, age + 1, used, stops)[0]
            best = (cost, None)
        if age >= rules.min_stint and stops < rules.max_stops:
            for cj in range(len(comps)):
                cost = model.pit_loss + f(lap, cj, 0, used | 1 << cj, stops + 1)[0]
                if cost < best[0]:
                    best = (cost, cj)
        return best

    start = min(range(len(comps)), key=lambda ci: f(0, ci, 0, 1 << ci, 0)[0])
    total = f(0, start, 0, 1 << start, 0)[0]
    if total == INF:
        raise ValueError("no legal strategy exists for these rules")

    stints, lap, ci, age, used, stops = [], 0, start, 0, 1 << start, 0
    stint_start = 0
    while lap < n_laps:
        action = f(lap, ci, age, used, stops)[1]
        if action is None:
            lap, age = lap + 1, age + 1
        else:
            stints.append((comps[ci], lap - stint_start))
            stint_start, ci, age, used, stops = lap, action, 0, used | 1 << action, stops + 1
    stints.append((comps[ci], lap - stint_start))
    return total, tuple(stints)


def _compositions(n: int, k: int, lo: int, hi: int):
    if k == 1:
        if lo <= n <= hi:
            yield (n,)
        return
    for first in range(lo, min(hi, n - lo * (k - 1)) + 1):
        for rest in _compositions(n - first, k - 1, lo, hi):
            yield (first, *rest)


def brute_force(model, n_laps: int, rules: Rules) -> list[tuple[float, Strategy]]:
    """Every legal strategy with its simulated time, sorted fastest first."""
    hi = rules.max_stint if rules.max_stint is not None else n_laps
    out = []
    for k in range(1, rules.max_stops + 2):
        for lens in _compositions(n_laps, k, rules.min_stint, hi):
            for comps in itertools.product(rules.compounds, repeat=k):
                strategy = tuple(zip(comps, lens))
                if is_legal(strategy, n_laps, rules):
                    out.append((simulate_race(model, strategy), strategy))
    out.sort(key=lambda x: x[0])
    return out
