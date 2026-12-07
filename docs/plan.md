# Plan: Temperature Converter Library

## Task Plan

| Order | Sprint | Ticket | Title | Parent FR | Owner | Estimate (h) | Dependencies |
|---|---|---|---|---|---|---:|---|
| 1 | 1 | TKT-005 | Implement shared absolute-zero validation helpers | TKT-001 | Software Engineer 1 | 2 | - |
| 2 | 1 | TKT-004 | Implement Celsius-to-Fahrenheit conversion function | TKT-003 | Software Engineer 1 | 2 | TKT-005 |
| 3 | 1 | TKT-009 | Implement Fahrenheit-to-Celsius conversion function | TKT-002 | Software Engineer 2 | 2 | TKT-005 |
| 4 | 1 | TKT-008 | Expose package API and complete unit test coverage | TKT-003 | Software Engineer 2 | 2 | TKT-004, TKT-009 |
| 5 | 1 | TKT-007 | Add QA integration tests for package public API | TKT-001 | QA Engineer | 3 | TKT-008 |
| 6 | 1 | TKT-006 | Run full regression and verify FR acceptance criteria | TKT-002 | QA Engineer | 1 | TKT-007 |

## Resource Plan

| Person | Role | Tickets | Planned Hours |
|---|---|---|---:|
| Engineering Manager | Planning and coordination | TKT-001, TKT-002, TKT-003, TKT-004, TKT-005, TKT-006, TKT-007, TKT-008, TKT-009 | 2 |
| Product Manager | Requirements and FR management | TKT-001, TKT-002, TKT-003 | 1 |
| Tech Lead | Design, plan review, code review, final test oversight | TKT-001, TKT-002, TKT-003, TKT-004, TKT-005, TKT-006, TKT-007, TKT-008, TKT-009 | 2 |
| Software Engineer 1 | Implementation | TKT-005, TKT-004 | 4 |
| Software Engineer 2 | Implementation | TKT-009, TKT-008 | 4 |
| QA Engineer | Integration tests and regression verification | TKT-007, TKT-006 | 4 |

## Sprint Fit

All planned work fits within sprint capacity of 16 hours per person:
- Software Engineer 1: 4h
- Software Engineer 2: 4h
- QA Engineer: 4h
- Tech Lead: 2h
- Product Manager: 1h
- Engineering Manager: 2h

## Notes

- FR coverage:
  - TKT-001 Validate inputs against absolute zero: TKT-005, TKT-007
  - TKT-002 Convert Fahrenheit to Celsius: TKT-009, TKT-006
  - TKT-003 Convert Celsius to Fahrenheit: TKT-004, TKT-008
- Implementation sequence follows /docs/design.md.
- QA tasks are integration-focused and occur after public API exposure.
- No UI, CLI, or network scope is included.
