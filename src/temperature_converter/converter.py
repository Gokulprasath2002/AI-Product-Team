"""Temperature conversion functions."""

from src.temperature_converter.validation import validate_fahrenheit


def fahrenheit_to_celsius(fahrenheit: float) -> float:
    """Convert a Fahrenheit temperature to Celsius."""
    validate_fahrenheit(fahrenheit)
    return (fahrenheit - 32) * 5 / 9
