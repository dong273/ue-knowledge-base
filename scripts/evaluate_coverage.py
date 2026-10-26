#!/usr/bin/env python3
"""Evaluate coverage/abstention queries against a built index.

Datasets: tests/data/coverage_queries.json is the calibration (tune) split —
its labels informed the generic grounding thresholds in query.py. Pass
--dataset multiple times (CI passes the tune split plus the independent
tests/data/coverage_heldout.json, which is labelled by intent before
evaluation and must never be used to re-tune thresholds).

Expected coverage semantics:

- ``supported``: exact match required — the corpus must ground the answer.
- ``weak``: observed ``weak`` or ``none`` both pass; ``supported`` is an
  over-claim and fails.
- ``none``: the envelope must refuse (no hits handed to the agent).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from ue_knowledge.query import query_envelope


def evaluate_dataset(rows: list[dict], db: Path, model: str | None) -> tuple[list[dict], list[dict]]:
    report = []
    failures = []
    for row in rows:
        envelope = query_envelope(row["query"], chroma_dir=db, model_name=model)
        status = envelope["coverage"]["status"]
        top_source = envelope["hits"][0]["source"] if envelope["hits"] else None
        result = {**row, "observed_coverage": status, "top_source": top_source}
        report.append(result)
        expected = row["expected_coverage"]
        if expected == "weak":
            matched = status in {"weak", "none"}
        else:
            matched = status == expected
        if not matched:
            failures.append(result)
        expected_source = row.get("expected_source_contains")
        if expected_source and not any(expected_source in hit["source"] for hit in envelope["hits"][:3]):
            failures.append({**result, "failure": "expected source not in top 3"})
        expected_heading = row.get("expected_heading_contains")
        if expected_heading and not any(
            expected_heading.casefold() in hit["heading"].casefold()
            for hit in envelope["hits"][:3]
        ):
            failures.append({**result, "failure": "expected heading not in top 3"})
        if envelope.get("scope") != row.get("expected_scope", "public"):
            failures.append({**result, "failure": "unexpected scope"})
    return report, failures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--dataset",
        type=Path,
        action="append",
        default=None,
        help="dataset path (repeatable; default: calibration + held-out)",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    datasets = args.dataset or [
        REPO_ROOT / "tests/data/coverage_queries.json",
        REPO_ROOT / "tests/data/coverage_heldout.json",
    ]

    dataset_reports = []
    failures = []
    categories: set[str] = set()
    for dataset in datasets:
        rows = json.loads(dataset.read_text(encoding="utf-8"))
        report, dataset_failures = evaluate_dataset(rows, args.db, args.model)
        for failure in dataset_failures:
            failure["dataset"] = dataset.name
        unsupported = [row for row in report if row.get("expected_coverage") == "none"]
        false_positives = [row for row in unsupported if row["observed_coverage"] != "none"]
        dataset_reports.append(
            {
                "dataset": dataset.name,
                "queries": len(rows),
                "failures": len(dataset_failures),
                "categories": sorted({row.get("category") for row in rows}),
                "unsupported_queries": len(unsupported),
                "unsupported_false_positives": len(false_positives),
                "unsupported_false_positive_rate": (
                    len(false_positives) / len(unsupported) if unsupported else 0.0
                ),
                "results": report,
            }
        )
        categories.update({row.get("category") for row in rows})
        failures.extend(dataset_failures)
        if unsupported and len(false_positives) / len(unsupported) > 0.10:
            failures.append(
                {
                    "dataset": dataset.name,
                    "failure": "unsupported-query false-positive rate exceeds 10%",
                    "rate": len(false_positives) / len(unsupported),
                }
            )

    required_categories = {"chapter", "confusable", "natural_zh", "unsupported"}
    if not required_categories.issubset(categories):
        failures.append(
            {
                "failure": "coverage datasets missing required category",
                "missing": sorted(required_categories - categories),
            }
        )

    payload = {
        "schema_version": 2,
        "datasets": [
            {key: value for key, value in report.items() if key != "results"}
            for report in dataset_reports
        ],
        "queries": sum(report["queries"] for report in dataset_reports),
        "failures": len(failures),
        "pass": not failures,
        "results": [result for report in dataset_reports for result in report["results"]],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
