# BRD: Personal Expense Tracker (CLI)

## 1. Background
Young professionals lose track of small daily spending. They want a fast,
offline tool to record expenses and see where their money goes.

## 2. Goal
A command-line app that records expenses and shows simple monthly summaries.

## 3. Users
One person on their own laptop. No login, no network.

## 4. Business requirements
- BR-1: The user can add an expense with amount, category, date (default today) and an optional note.
- BR-2: The user can list expenses, filtered by month and/or category.
- BR-3: The user can delete an expense by its ID.
- BR-4: The user can see a monthly summary: total spent and total per category.
- BR-5: Data is kept between runs in a local file.

## 5. Non-functional requirements
- Python 3.10+, standard library only.
- Invalid input (negative amount, bad date) shows a clear error and does not crash.
- Each command responds in under 1 second for 10,000 expenses.

## 6. Out of scope
Multi-user, cloud sync, currencies, budgets, charts.

## 7. Success criteria
All BRs work from the command line and have automated tests.
