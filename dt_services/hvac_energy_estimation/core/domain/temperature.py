import math


def celsius_to_fahrenheit(celsius: float) -> float:
    if isinstance(celsius, bool) or not isinstance(celsius, (int, float)) or not math.isfinite(celsius):
        raise ValueError("celsius must be a finite number.")
    return (celsius * 1.8) + 32


def celsius_difference_to_fahrenheit(difference_c: float) -> float:
    if (
        isinstance(difference_c, bool)
        or not isinstance(difference_c, (int, float))
        or not math.isfinite(difference_c)
    ):
        raise ValueError("difference_c must be a finite number.")
    return difference_c * 1.8


def wet_bulb_celsius(dry_bulb_c: float, relative_humidity_percent: float) -> float:
    """Stull's empirical wet-bulb approximation at standard sea-level pressure."""
    if (
        isinstance(dry_bulb_c, bool)
        or not isinstance(dry_bulb_c, (int, float))
        or not math.isfinite(dry_bulb_c)
        or not -20 <= dry_bulb_c <= 50
    ):
        raise ValueError("dry_bulb_c must be between -20 and 50 degrees Celsius.")
    if (
        isinstance(relative_humidity_percent, bool)
        or not isinstance(relative_humidity_percent, (int, float))
        or not math.isfinite(relative_humidity_percent)
        or not 5 <= relative_humidity_percent <= 99
    ):
        raise ValueError("relative_humidity_percent must be between 5 and 99 percent.")

    humidity = relative_humidity_percent
    value = (
        dry_bulb_c * math.atan(0.151977 * math.sqrt(humidity + 8.313659))
        + math.atan(dry_bulb_c + humidity)
        - math.atan(humidity - 1.676331)
        + 0.00391838 * humidity**1.5 * math.atan(0.023101 * humidity)
        - 4.686035
    )
    return value
