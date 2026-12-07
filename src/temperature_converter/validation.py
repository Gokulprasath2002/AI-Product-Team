"""Shared validation helpers for temperature bounds."""

ABSOLUTE_ZERO_C = -273.15
ABSOLUTE_ZERO_F = -459.67


def validate_celsius(value: float) -> None:
    """Raise ValueError when a Celsius temperature is below absolute zero."""
    if value < ABSOLUTE_ZERO_C:
        raise ValueError(
            f"Celsius temperature cannot be below absolute zero ({ABSOLUTE_ZERO_C} C)"
        )


def validate_fahrenheit(value: float) -> None:
    """Raise ValueError when a Fahrenheit temperature is below absolute zero."""
    if value < ABSOLUTE_ZERO_F:
        raise ValueError(
            f"Fahrenheit temperature cannot be below absolute zero ({ABSOLUTE_ZERO_F} F)"
        )
