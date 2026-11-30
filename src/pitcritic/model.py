"""Lap-time model, legal-strategy rules, and the full-race simulator."""

from dataclasses import dataclass, field, replace

Strategy = tuple[tuple[str, int], ...]  # ((compound, laps_in_stint), ...)


@dataclass(frozen=True)
class Rules:
    """Legal-strategy rules. Defaults are placeholders for the project owner's decisions."""

    compounds: tuple[str, ...] = ("SOFT", "MEDIUM", "HARD")
    min_stint: int = 5
    max_stint: int | None = None
    max_stops: int = 3
    require_two_compounds: bool = True

    def __post_init__(self) -> None:
        if self.min_stint < 1:
            raise ValueError("min_stint must be >= 1")


@dataclass(frozen=True)
class Model:
    """t(lap, compound, age) = base[c] + deg[c] * age + fuel * lap + offset.

    age is 1 on the first lap of a stint on fresh tyres. `fuel` is the shared per-lap
    slope, so it also absorbs track evolution.
    """

    base: dict[str, float]
    deg: dict[str, float]
    fuel: float
    pit_loss: float
    offset: float = 0.0
    driver_offsets: dict[str, float] = field(default_factory=dict)
    lap1_penalty: float = 0.0

    def lap_time(self, lap: int, compound: str, age: int) -> float:
        return self.base[compound] + self.deg[compound] * age + self.fuel * lap + self.offset

    def for_driver(self, driver: str) -> "Model":
        return replace(self, offset=self.driver_offsets[driver])


def is_legal(strategy: Strategy, n_laps: int, rules: Rules) -> bool:
    if not strategy or sum(n for _, n in strategy) != n_laps:
        return False
    if len(strategy) - 1 > rules.max_stops:
        return False
    for compound, n in strategy:
        if compound not in rules.compounds or n < rules.min_stint:
            return False
        if rules.max_stint is not None and n > rules.max_stint:
            return False
    return not (rules.require_two_compounds and len({c for c, _ in strategy}) < 2)


def simulate_race(model, strategy: Strategy, start_ages: tuple[int, ...] | None = None) -> float:
    """Total race time in seconds; `model` needs .lap_time(lap, compound, age) and .pit_loss.

    start_ages[i] is the number of laps already on stint i's tyres (0 = fresh), so its first lap
    has age start_ages[i] + 1. Omitted means every stint starts fresh. model.lap1_penalty (default 0) is
    added once for the standing start; it shifts every strategy equally, so the optimizer ignores it.
    """
    if start_ages is not None and len(start_ages) != len(strategy):
        raise ValueError("start_ages must have one entry per stint")
    total, lap = 0.0, 0
    for i, (compound, n) in enumerate(strategy):
        used = start_ages[i] if start_ages is not None else 0
        for age in range(used + 1, used + n + 1):
            lap += 1
            total += model.lap_time(lap, compound, age)
    return total + model.pit_loss * (len(strategy) - 1) + getattr(model, "lap1_penalty", 0.0)
