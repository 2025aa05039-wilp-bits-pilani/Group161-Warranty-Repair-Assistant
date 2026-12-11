# RepairDesk

A local warranty and repair-pickup portal built with Python and Streamlit.
Customers can check synthetic product records, choose a pickup window, review
and confirm a request, and retrieve saved bookings by reference. Pickup actions
are simulated; the application does not contact couriers or collect payments.

## Project structure

```text
app.py                     Streamlit entry point
repairdesk/
  ui.py                    Portal screens and session lifecycle
  dialogue.py              Conversation state and confirmation guardrails
  nlu.py                   Intent, serial, date and reference parsing
  services.py              Warranty rules and in-memory fixture service
  storage.py               SQLite bookings and shared pickup capacity
  paths.py                 Application resource paths
assets/portal.css          Portal styling
data/                      Synthetic product, policy and schedule fixtures
tests/                     Unit, regression, storage and UI tests
scripts/
  local_server.py          Start, inspect or stop the main local server
  check_startup.py         Check an isolated real server
  evaluate.py              Run tests and scripted conversations
  package_app.py           Export application source only
  _artifacts.py            Enforce external output locations
.streamlit/config.toml     Theme and viewer settings
requirements.txt           Runtime dependency
requirements-dev.txt       Runtime and test dependencies
requirements-lock.txt      Complete tested Python 3.12 environment
AGENTS.md                  Project conventions for future changes
```

## Setup

Use Python 3.12. Windows, macOS and Linux use the same application source;
a VM follows the instructions for its guest operating system. No API keys are
required. Create a fresh virtual environment on each machine; do not copy a
macOS virtual environment to Windows or Linux.

On Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

On macOS/Linux:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

In commands below, replace `.venv/bin/python` with
`.\.venv\Scripts\python.exe` on Windows. In PyCharm, select the
project's `.venv` interpreter. For runtime-only installation, use
`requirements.txt`. The lock file records the full macOS Python 3.12 environment;
use `requirements-dev.txt` for normal installation so pip resolves dependencies
for the destination OS. Timezone data is an explicit runtime dependency for
systems without a system timezone database. Initial installation needs internet
access or a suitable package cache.

## Run

The background-server helper works on Windows, macOS and Linux. On Windows:

```powershell
.\.venv\Scripts\python.exe scripts/local_server.py start
.\.venv\Scripts\python.exe scripts/local_server.py status
.\.venv\Scripts\python.exe scripts/local_server.py stop
```

On macOS/Linux:

```bash
.venv/bin/python scripts/local_server.py start
.venv/bin/python scripts/local_server.py status
.venv/bin/python scripts/local_server.py stop
```

The main server binds to `http://127.0.0.1:8501`. It does not watch source files;
stop and start it after Python changes. Its process state and logs are kept in
the ignored `.local-run/` directory.

For automatic reload during development:

```bash
.venv/bin/python -m streamlit run app.py
```

The Windows equivalent is:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open `http://localhost:8501` in a browser on the machine running the app. Ctrl+C
stops a foreground server. If the port is occupied, add `--server.port=8502` to
the foreground command and use that port in the browser. For a VM, a browser
inside the guest avoids host/guest networking configuration.

## Use the portal

Start with `Check LAP1001`, `Book repair for MOB2001 tomorrow`, or select a date
and window in **Pickup calendar**. **Review this pickup** returns to the
assistant for validation. A request is saved only after the current summary is
confirmed with **Confirm pickup** or a supported affirmative reply. Declining
leaves capacity unchanged.

The catalogue contains LAP1001, LAP1002 and MOB2001. The stored purchase date is
authoritative; a conflicting invoice date must be corrected. Coverage explains
time eligibility for assessment, not a guarantee of free repair. The synthetic
policy allows clearly labelled paid assessment for expired warranties.

The calendar uses the current Asia/Kolkata date and offers morning and afternoon
windows for the next seven days. Saved bookings and shared capacity live in
`.local-data/repairs.sqlite3`. A new conversation clears chat state but keeps
confirmed pickups. Track a saved reference in **Track a pickup** and download its
confirmation as JSON. `WARRANTY_DB_PATH` can select another local database file.
Keep the database when moving an installation if its bookings must be retained.

## Tests and developer outputs

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/evaluate.py
.venv/bin/python scripts/check_startup.py
.venv/bin/python scripts/package_app.py
```

Generated outputs go to the sibling `../RepairDesk-Submission/` directory:
`evidence/` contains evaluation/startup results and `packages/RepairDesk-App.zip`
contains application source. Set `REPAIRDESK_ARTIFACTS_DIR` to choose another
external root, or pass `--output-dir` to an export script. Paths inside the app
repository are rejected. Reports, PDFs, submission materials, screenshots and
export archives do not belong in this repository.

Tests use fixed dates and isolated temporary databases. They do not consume the
running portal's capacity. The core assistant defaults to an in-memory fixture
service for reproducible scenarios; the UI injects the persistent local service.

`.github/workflows/checks.yml` runs dependency checks, tests, ten conversation
scenarios, real startup, the managed-server lifecycle and source packaging on
Windows, macOS and Linux after a GitHub push. A workflow file alone does not
establish that its remote runs passed.

## Guardrails and boundaries

Unknown products, invalid purchase records and conflicting dates block booking.
Ambiguous choices require clarification. Corrections invalidate old approvals,
and confirmation rechecks the exact product, coverage and pickup details.
SQLite checks capacity and inserts the booking in one transaction; failures roll
back. Queries use bound parameters, and responses report success only from a
saved service result.

The parser supports documented English patterns, with basic handling for some
unrelated booking requests. This is a single-machine sandbox without login,
booking ownership checks, rate limiting, real courier integration or confirmed
booking cancellation. Test results describe the fixed synthetic workload.
