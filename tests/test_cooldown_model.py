import numpy as np

from cbpi.extension.mashstep import estimate_cooldown_target_time


def test_estimates_target_time_with_unknown_ambient_temperature():
    ambient = 12.0
    cooling_constant = 0.002
    times = np.linspace(1_700_000_000.0, 1_700_001_200.0, 301)
    temperatures = ambient + (95.0 - ambient) * np.exp(
        -cooling_constant * (times - times[0])
    )
    target = 22.0
    expected = times[0] + np.log((95.0 - ambient) / (target - ambient)) / cooling_constant

    actual = estimate_cooldown_target_time(times, temperatures, target)

    assert actual == expected or abs(actual - expected) < 1.0


def test_ignores_sensor_noise_when_only_small_temperature_difference_remains():
    rng = np.random.default_rng(7)
    ambient = 10.0
    cooling_constant = 0.0015
    elapsed = np.linspace(0.0, 1400.0, 351)
    temperatures = ambient + 85.0 * np.exp(-cooling_constant * elapsed)
    temperatures += rng.normal(0.0, 0.05, len(temperatures))
    times = 1_700_000_000.0 + elapsed
    target = 20.0
    expected = times[0] + np.log(85.0 / (target - ambient)) / cooling_constant

    actual = estimate_cooldown_target_time(times, temperatures, target)

    assert temperatures[-1] - target < 0.5
    assert abs(actual - expected) < 20.0


def test_returns_none_when_coolant_temperature_is_above_target():
    ambient = 22.0
    elapsed = np.linspace(0.0, 1200.0, 301)
    temperatures = ambient + 70.0 * np.exp(-0.002 * elapsed)

    actual = estimate_cooldown_target_time(
        1_700_000_000.0 + elapsed, temperatures, 20.0
    )

    assert actual is None
