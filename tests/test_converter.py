import pytest

from src.temperature_converter.converter import fahrenheit_to_celsius
from src.temperature_converter.validation import ABSOLUTE_ZERO_F


def test_fahrenheit_to_celsius_converts_normal_values():
    assert fahrenheit_to_celsius(32) == 0
    assert fahrenheit_to_celsius(212) == 100


def test_fahrenheit_to_celsius_converts_negative_forty():
    assert fahrenheit_to_celsius(-40) == -40


def test_fahrenheit_to_celsius_allows_absolute_zero_boundary():
    assert fahrenheit_to_celsius(ABSOLUTE_ZERO_F) == pytest.approx(-273.15)


def test_fahrenheit_to_celsius_raises_below_absolute_zero():
    with pytest.raises(ValueError):
        fahrenheit_to_celsius(ABSOLUTE_ZERO_F - 0.01)
