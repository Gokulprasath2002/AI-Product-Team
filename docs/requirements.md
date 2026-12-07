# Requirements: Temperature Converter Library

## Summary
Build a small Python library that converts temperatures between Celsius and Fahrenheit. The library must validate inputs and reject any temperature below absolute zero by raising `ValueError`.

## Functional Requirements

**FR-1: Convert Celsius to Fahrenheit**  
The library shall provide a function to convert a Celsius temperature to Fahrenheit.  
Acceptance criteria:
- Given a valid Celsius input, the function returns the equivalent Fahrenheit value.
- The conversion uses the standard formula `F = (C × 9/5) + 32`.
- Inputs below absolute zero in Celsius are rejected with `ValueError`.

**FR-2: Convert Fahrenheit to Celsius**  
The library shall provide a function to convert a Fahrenheit temperature to Celsius.  
Acceptance criteria:
- Given a valid Fahrenheit input, the function returns the equivalent Celsius value.
- The conversion uses the standard formula `C = (F - 32) × 5/9`.
- Inputs below absolute zero in Fahrenheit are rejected with `ValueError`.

**FR-3: Validate against absolute zero**  
The library shall reject any input temperature below absolute zero with `ValueError`.  
Acceptance criteria:
- Celsius inputs less than `-273.15` raise `ValueError`.
- Fahrenheit inputs less than `-459.67` raise `ValueError`.
- Exactly absolute zero is allowed.

## Non-Functional Requirements
- The library shall be implemented in Python.
- The library shall be small and focused on conversion logic only.
- No UI, CLI, or network functionality shall be included.

## Assumptions
- The library exposes callable conversion functions rather than a user interface.
- Numeric inputs are accepted as Python numeric types.
- Rounding/formatting behavior is left to the caller unless otherwise specified later.
