"""Temperature conversion functions."""

from src.temperature_converter.validation import validate_celsius, validate_fahrenheit


def celsius_to_fahrenheit(celsius: float) -> float:
    """Convert Celsius to Fahrenheit after validating the input."""
    validate_celsius(celsius)
    return (celsius * 9 / 5) + 32


def fahrenheit_to_celsius(fahrenheit: float) -> float:
    """Convert Fahrenheit to Celsius after validating the input."""
    validate_fahrenheit(fahrenheit)
    return (fahrenheit - 32) * 5 / 9
