import pytest

from src.temperature_converter.converter import celsius_to_fahrenheit
from src.temperature_converter.validation import ABSOLUTE_ZERO_C


def test_celsius_to_fahrenheit_converts_freezing_point():
    assert celsius_to_fahrenheit(0) == 32


def test_celsius_to_fahrenheit_converts_boiling_point():
    assert celsius_to_fahrenheit(100) == 212


def test_celsius_to_fahrenheit_converts_negative_forty():
    assert celsius_to_fahrenheit(-40) == -40


def test_celsius_to_fahrenheit_allows_absolute_zero():
    assert celsius_to_fahrenheit(ABSOLUTE_ZERO_C) == pytest.approx(-459.67)


def test_celsius_to_fahrenheit_raises_below_absolute_zero():
    with pytest.raises(ValueError):
        celsius_to_fahrenheit(ABSOLUTE_ZERO_C - 0.01)
