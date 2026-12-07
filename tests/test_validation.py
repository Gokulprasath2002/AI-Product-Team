import pytest

from src.temperature_converter.validation import (
    ABSOLUTE_ZERO_C,
    ABSOLUTE_ZERO_F,
    validate_celsius,
    validate_fahrenheit,
)


def test_validate_celsius_allows_absolute_zero():
    assert validate_celsius(ABSOLUTE_ZERO_C) is None


def test_validate_celsius_raises_below_absolute_zero():
    with pytest.raises(ValueError):
        validate_celsius(ABSOLUTE_ZERO_C - 0.01)


def test_validate_fahrenheit_allows_absolute_zero():
    assert validate_fahrenheit(ABSOLUTE_ZERO_F) is None


def test_validate_fahrenheit_raises_below_absolute_zero():
    with pytest.raises(ValueError):
        validate_fahrenheit(ABSOLUTE_ZERO_F - 0.01)
