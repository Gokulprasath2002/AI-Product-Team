# Technical Design: Temperature Converter Library

## Overview
This project delivers a small Python library that converts temperatures between Celsius and Fahrenheit and validates values against absolute zero. The implementation is intentionally minimal and limited to library code only, consistent with the BRD and requirements. No UI, CLI, persistence, or network behavior is included.

## Goals
- Provide a function to convert Celsius to Fahrenheit.
- Provide a function to convert Fahrenheit to Celsius.
- Reject temperatures below absolute zero with `ValueError`.
- Keep the implementation simple, readable, and well-tested.

## Scope
In scope:
- Python library functions for temperature conversion.
- Shared validation logic for absolute-zero checks.
- Unit tests and QA integration-style tests for public library behavior.

Out of scope:
- CLI commands
- Web/API endpoints
- Database or file storage
- Packaging/publishing automation unless requested later

## Technology Choices
- Language: Python 3
- Test framework: `pytest`
- Dependencies: standard library only for implementation

Rationale:
- Requirements call for Python.
- Conversion logic is small and does not need third-party runtime dependencies.
- `pytest` is the expected test framework for this repository layout.

## Proposed File Layout

```text
/docs/
  brd.md
  requirements.md
  design.md
/src/
  temperature_converter/
    __init__.py
    converter.py
    validation.py
/tests/
  test_converter.py
  test_library_integration.py
```

## Module Design

### `src/temperature_converter/validation.py`
Purpose:
- Hold absolute-zero constants.
- Provide shared validation helpers used by conversion functions.

Proposed contents:
- `ABSOLUTE_ZERO_C = -273.15`
- `ABSOLUTE_ZERO_F = -459.67`
- `validate_celsius(value: float) -> None`
- `validate_fahrenheit(value: float) -> None`

Behavior:
- If a Celsius value is less than `ABSOLUTE_ZERO_C`, raise `ValueError`.
- If a Fahrenheit value is less than `ABSOLUTE_ZERO_F`, raise `ValueError`.
- Exactly absolute zero is valid.

Notes:
- Validation helpers return `None` on success and raise on invalid input.
- Numeric input handling stays simple: callers pass Python numeric types as assumed by requirements.

### `src/temperature_converter/converter.py`
Purpose:
- Implement the public conversion functions.

Proposed contents:
- `celsius_to_fahrenheit(celsius: float) -> float`
- `fahrenheit_to_celsius(fahrenheit: float) -> float`

Behavior:
- `celsius_to_fahrenheit`:
  - Calls `validate_celsius`.
  - Returns `(celsius * 9 / 5) + 32`.
- `fahrenheit_to_celsius`:
  - Calls `validate_fahrenheit`.
  - Returns `(fahrenheit - 32) * 5 / 9`.

Notes:
- Validation occurs before conversion.
- No rounding is applied; raw numeric result is returned.

### `src/temperature_converter/__init__.py`
Purpose:
- Expose the intended public API.

Proposed exports:
- `celsius_to_fahrenheit`
- `fahrenheit_to_celsius`

This allows consumers to import directly from the package:

```python
from temperature_converter import celsius_to_fahrenheit, fahrenheit_to_celsius
```

## Data Model
This library has no persistent data model.

Only constant values are defined:
- `ABSOLUTE_ZERO_C: float = -273.15`
- `ABSOLUTE_ZERO_F: float = -459.67`

## Functional Requirement Mapping

### TKT-001 / FR-3: Validate inputs against absolute zero
Mapped code:
- `src/temperature_converter/validation.py`
- Used by both conversion functions in `src/temperature_converter/converter.py`

Acceptance mapping:
- Celsius `< -273.15` -> `ValueError`
- Fahrenheit `< -459.67` -> `ValueError`
- Equality to absolute zero allowed

### TKT-002 / FR-2: Convert Fahrenheit to Celsius
Mapped code:
- `src/temperature_converter/converter.py::fahrenheit_to_celsius`
- Validation dependency on `validate_fahrenheit`

Acceptance mapping:
- Formula: `(F - 32) * 5 / 9`
- Valid inputs return converted value
- Invalid inputs below absolute zero raise `ValueError`

### TKT-003 / FR-1: Convert Celsius to Fahrenheit
Mapped code:
- `src/temperature_converter/converter.py::celsius_to_fahrenheit`
- Validation dependency on `validate_celsius`

Acceptance mapping:
- Formula: `(C * 9 / 5) + 32`
- Valid inputs return converted value
- Invalid inputs below absolute zero raise `ValueError`

## Error Handling
- Below-absolute-zero inputs raise `ValueError`.
- Error messages should be clear and unit-specific, for example:
  - `Celsius temperature cannot be below absolute zero (-273.15 C)`
  - `Fahrenheit temperature cannot be below absolute zero (-459.67 F)`

The exact message text is less important than consistently raising `ValueError`, but clear messages improve maintainability and debugging.

## Testing Strategy

### Unit tests: `tests/test_converter.py`
Test the conversion and validation behavior at function level.

Planned test cases:
- `celsius_to_fahrenheit(0) == 32`
- `celsius_to_fahrenheit(100) == 212`
- `celsius_to_fahrenheit(-40) == -40`
- `celsius_to_fahrenheit(-273.15) == -459.67`
- `celsius_to_fahrenheit` raises `ValueError` for values below `-273.15`
- `fahrenheit_to_celsius(32) == 0`
- `fahrenheit_to_celsius(212) == 100`
- `fahrenheit_to_celsius(-40) == -40`
- `fahrenheit_to_celsius(-459.67) == -273.15`
- `fahrenheit_to_celsius` raises `ValueError` for values below `-459.67`

Implementation notes:
- Use `pytest.approx` where floating-point comparison is appropriate.
- Keep tests focused on public behavior, not internal implementation.

### QA integration-style tests: `tests/test_library_integration.py`
Purpose:
- Verify the package’s public API can be imported and used as intended.
- Confirm end-to-end behavior through package exports rather than module internals.

Planned test cases:
- Import public functions from `temperature_converter`
- Call both public functions successfully with valid values
- Validate that public functions raise `ValueError` on below-absolute-zero inputs
- Verify absolute-zero boundary values are accepted through the package API

## Test Execution
- Run with `pytest`.
- All tests should live under `/tests/`.
- No external services or environment setup should be required.

## Implementation Notes
- Prefer straightforward functions over classes; classes are unnecessary for this scope.
- Keep validation logic centralized to avoid duplicate threshold values.
- Keep module responsibilities narrow and easy to review.
- Maintain stable public API through `__init__.py` exports.

## Feasibility
The proposed design is low-risk and feasible within a small sprint. The work is independent, straightforward, and aligns directly with the stated BRD and requirements.

## How to Review Done Work
Reviewers should confirm:
- Only library functionality was added.
- Public API exists and is importable from the package root.
- Conversion formulas match requirements.
- Below-absolute-zero values raise `ValueError`.
- Boundary values at absolute zero are accepted.
- Tests cover both happy-path and failure-path scenarios.
