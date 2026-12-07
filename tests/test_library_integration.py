import pytest

from src.temperature_converter import fahrenheit_to_celsius
from src.temperature_converter.validation import ABSOLUTE_ZERO_F


def test_package_exports_fahrenheit_to_celsius():
    assert fahrenheit_to_celsius(212) == 100


def test_package_export_allows_absolute_zero_boundary():
    assert fahrenheit_to_celsius(ABSOLUTE_ZERO_F) == pytest.approx(-273.15)
