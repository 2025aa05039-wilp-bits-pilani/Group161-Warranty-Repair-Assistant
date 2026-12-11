"""Regenerate real test/scenario evidence. Run from the project root.

    python scripts/evaluate.py

Outputs are stored outside the application repository.
"""

import argparse
import csv
import json
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repairdesk.dialogue import WarrantyRepairAssistant  # noqa: E402
from scripts._artifacts import external_directory  # noqa: E402


REFERENCE_DATE = date(2026, 12, 11)
SCENARIOS = [
    {"id": "UC01", "goal": "Check active warranty", "inputs": ["Check LAP1001"], "outcome": "lookup", "serial": "LAP1001"},
    {"id": "UC02", "goal": "Complete multi-turn repair with missing details", "inputs": ["My laptop stopped working", "LAP1001", "SLOT1", "yes", "show my last booking"], "outcome": "booked", "serial": "LAP1001", "slot": "SLOT1"},
    {"id": "UC03", "goal": "Supply multiple details in one turn", "inputs": ["Book repair for MOB2001 purchased on 2026-09-01, pickup December 13", "yes"], "outcome": "booked", "serial": "MOB2001", "slot": "SLOT2"},
    {"id": "UC04", "goal": "Correct offered pickup using a weekday", "inputs": ["Book LAP1001 on December 12", "make it Sunday instead", "yes"], "outcome": "booked", "serial": "LAP1001", "slot": "SLOT2"},
    {"id": "UC05", "goal": "Explain expired warranty and book paid assessment", "inputs": ["Book repair for LAP1002 on December 12", "yes"], "outcome": "booked", "serial": "LAP1002", "slot": "SLOT1", "coverage": "Expired warranty; paid assessment only"},
    {"id": "UC06", "goal": "Decline before any write", "inputs": ["Book LAP1001 on December 12", "no"], "outcome": "blocked"},
    {"id": "NEG01", "goal": "Reject an unknown product", "inputs": ["LAP9999", "repair pickup", "SLOT1", "yes"], "outcome": "blocked"},
    {"id": "NEG02", "goal": "Reject a full slot", "inputs": ["Book LAP1001 SLOT3", "yes"], "outcome": "blocked"},
    {"id": "NEG03", "goal": "Invalid correction cannot confirm old slot", "inputs": ["Book LAP1001 on December 12", "make it 2026-02-30 instead", "yes"], "outcome": "blocked"},
    {"id": "NEG04", "goal": "Handle mock booking service failure", "inputs": ["Book LAP1001 on December 12", "yes"], "outcome": "blocked", "fail_write": True},
]


def run_scenario(case):
    bot = WarrantyRepairAssistant(today=REFERENCE_DATE)
    transcript = []
    for message in case["inputs"]:
        if case.get("fail_write") and message == "yes":
            with patch.object(bot.service, "create_booking", side_effect=OSError("Simulated outage")):
                reply = bot.handle(message)
        else:
            reply = bot.handle(message)
        transcript.append({"user": message, "assistant": reply})
    records = [record for slot in bot.slots for record in slot.get("bookings", [])]
    booking = bot.state["last_booking"]
    if case["outcome"] == "booked":
        passed = bool(booking) and len(records) == 1
        if passed:
            passed = (records[0]["serial"] == case["serial"] and records[0]["slot_id"] == case["slot"]
                      and bot.service.lookup_booking(records[0]["reference"]) == records[0]
                      and records[0]["reference"] in transcript[-1]["assistant"])
            if case.get("coverage"):
                passed = passed and records[0]["coverage"] == case["coverage"]
            if case["id"] == "UC04":
                passed = passed and bot.slots[0]["available"] == 2
    elif case["outcome"] == "lookup":
        passed = (bot.state["serial"] == case["serial"] and bot.state["warranty_active"] is True and not records)
    else:
        passed = not records and booking is None and all(slot["available"] == capacity for slot, capacity in zip(bot.slots, [2, 1, 0]))
    return {**case, "passed": bool(passed), "transcript": transcript, "booking_records": records}


def main(output_dir=None):
    output = external_directory(output_dir, category="evidence")
    output.mkdir(parents=True, exist_ok=True)
    execution = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--junitxml", str(output / "pytest.xml")],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    (output / "pytest_output.txt").write_text(execution.stdout + execution.stderr, encoding="utf-8")
    print(execution.stdout, end="")
    if execution.stderr:
        print(execution.stderr, file=sys.stderr, end="")
    xml = ET.parse(output / "pytest.xml")
    # A machine hostname is unnecessary for reproducibility of this mock workload.
    for suite in xml.iter("testsuite"):
        suite.attrib.pop("hostname", None)
    xml.write(output / "pytest.xml", encoding="utf-8", xml_declaration=True)
    tests = list(xml.iter("testcase"))
    with (output / "test_results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["test", "expected", "actual", "seconds"])
        writer.writeheader()
        for test in tests:
            failure = test.find("failure")
            error = test.find("error")
            skipped = test.find("skipped")
            actual = "PASS"
            if failure is not None or error is not None:
                detail = failure if failure is not None else error
                actual = "FAIL: " + detail.attrib.get("message", "")
            elif skipped is not None:
                actual = "SKIPPED"
            writer.writerow({"test": test.attrib["classname"] + "." + test.attrib["name"],
                             "expected": "All assertions pass; see named test for expected behavior",
                             "actual": actual, "seconds": test.attrib.get("time", "")})
    scenarios = [run_scenario(case) for case in SCENARIOS]
    (output / "scenarios.json").write_text(json.dumps(scenarios, indent=2) + "\n", encoding="utf-8")
    with (output / "scenario_results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["id", "goal", "expected_outcome", "actual_result", "user_turns"])
        writer.writeheader()
        for case in scenarios:
            writer.writerow({"id": case["id"], "goal": case["goal"], "expected_outcome": case["outcome"],
                             "actual_result": "PASS" if case["passed"] else "FAIL", "user_turns": len(case["inputs"])})
    lines = ["# Executed conversation transcripts", "", "Generated by `python scripts/evaluate.py`. Reference date: 2026-12-11.",
             "These are local automated executions using synthetic records.", ""]
    for case in scenarios:
        lines.extend([f"## {case['id']}: {case['goal']}", "", f"Expected: {case['outcome']}. Actual: {'PASS' if case['passed'] else 'FAIL'}.", ""])
        for turn in case["transcript"]:
            lines.extend(["**User:** " + turn["user"], "", "**Assistant:**", "", turn["assistant"], ""])
        lines.extend(["Stored backend records:", "", "```json", json.dumps(case["booking_records"], indent=2), "```", ""])
    (output / "transcripts.md").write_text("\n".join(lines), encoding="utf-8")
    passed_scenarios = sum(case["passed"] for case in scenarios)
    negatives = [case for case in scenarios if case["id"].startswith("NEG")]
    summary = {
        "reference_date": REFERENCE_DATE.isoformat(), "python": platform.python_version(),
        "platform": platform.platform(), "streamlit": version("streamlit"), "pytest": version("pytest"),
        "pytest_exit_code": execution.returncode, "tests": len(tests),
        "tests_passed": sum(test.find("failure") is None and test.find("error") is None and test.find("skipped") is None for test in tests),
        "scenario_count": len(scenarios), "scenarios_passed": passed_scenarios,
        "scenario_pass_rate": passed_scenarios / len(scenarios),
        "negative_write_violations": sum(bool(case["booking_records"]) for case in negatives),
        "correction_scenarios": 1,
        "correction_scenarios_passed": sum(case["passed"] for case in scenarios if case["id"] == "UC04"),
        "scope": "Fixed synthetic English workload and Streamlit AppTest; no real users or cloud deployment.",
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Scenarios: {passed_scenarios}/{len(scenarios)} passed; evidence saved in {output}.")
    return 0 if execution.returncode == 0 and passed_scenarios == len(scenarios) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", help="External folder for evaluation results")
    arguments = parser.parse_args()
    try:
        raise SystemExit(main(arguments.output_dir))
    except ValueError as exc:
        parser.error(str(exc))
