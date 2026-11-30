from math import ceil

from pitcritic.population import SEEDS, build_population, split

SUZUKA, MONZA, SHANGHAI, YAS = 10006, 9912, 9998, 9839


def test_monza_population_rules():
    pop = build_population(MONZA)
    assert pop.penalised == ("12", "87")
    assert pop.no_fitted_curve == {"4": ("SOFT",), "30": ("SOFT",), "81": ("SOFT",)}
    assert len(pop.drivers) == 9
    assert not {"4", "12", "30", "81", "87"} & set(pop.drivers)


def test_yas_marina_soft_drivers_excluded():
    assert set(build_population(YAS).no_fitted_curve) == {"27", "44"}


def test_shanghai_population_drops_only_the_penalised_driver():
    pop = build_population(SHANGHAI)
    assert pop.penalised == ("7",)
    assert not pop.no_fitted_curve and not pop.missing_start_age
    assert len(pop.drivers) == 12


def test_splits_are_deterministic_disjoint_and_half_sized():
    drivers = build_population(SUZUKA).drivers
    for seed in SEEDS:
        train, test = split(drivers, seed)
        assert (train, test) == split(drivers, seed)
        assert not set(train) & set(test)
        assert set(train) | set(test) == set(drivers)
        assert len(train) == ceil(len(drivers) / 2)
    assert len({split(drivers, s)[0] for s in SEEDS}) > 1


def test_suzuka_soft_drivers_excluded_so_every_training_half_has_a_soft_free_population():
    pop = build_population(SUZUKA)
    assert pop.no_fitted_curve == {"7": ("SOFT",), "30": ("SOFT",), "55": ("SOFT",)}
    assert len(pop.drivers) == 16


def test_every_held_out_compound_is_fitted_in_every_split():
    from pitcritic.fit import clean_laps, fitted_compounds
    from pitcritic.strategy import real_strategies

    for key in (SUZUKA, MONZA, SHANGHAI, YAS):
        pop = build_population(key)
        strategies = real_strategies(key)
        for seed in SEEDS:
            train, test = split(pop.drivers, seed)
            fitted = set(fitted_compounds(clean_laps(key, set(train))))
            assert {c for d in test for c, _ in strategies[d]} <= fitted


def test_interlagos_few_calibration_laps_rule():
    pop = build_population(9869)
    assert pop.few_calibration_laps == ("1", "22", "31")
    assert not set(pop.few_calibration_laps) & set(pop.drivers)


def test_gated_races_lose_no_driver_to_the_calibration_rule():
    for key in (SUZUKA, MONZA, SHANGHAI):
        assert build_population(key).few_calibration_laps == ()
