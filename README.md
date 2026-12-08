# Group 161 — Warranty and Repair Assistant (starter)

This starter project demonstrates a task-oriented conversational assistant using **synthetic data** and a **simulated repair booking service**. It does not contact a real manufacturer, courier, or repair provider.

## Requirements
- Python 3.10 or newer
- Internet access for the initial package installation (unless packages are already installed)

## Run on Windows
Open PowerShell in this project folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Run tests
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Demo serial numbers
- `LAP1001` — sample laptop with 12-month warranty, purchased 2026-04-10
- `LAP1002` — sample laptop with expired warranty
- `MOB2001` — sample mobile with 24-month warranty

## Try this conversation
1. `I want a repair`
2. `LAP1001`
3. `repair pickup`
4. `SLOT1`
5. `yes`

Try `no` instead of `yes` to verify that no booking is created.

## Important limitations
- This is a starter implementation, not a finished submission.
- The dialogue router is intentionally simple and supports only basic patterns.
- The booking store is in memory and resets when the app restarts.
- Dates and policy rules are synthetic; improve validation and clarify the policy with your team.
- Expand the test suite to cover at least five use cases and two negative/edge cases, and record actual results/screenshots.
- Review, understand, modify, and test all code before submission.
