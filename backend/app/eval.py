"""Golden-set runner (doc 05 C27): `python -m app.eval tender.boq_parser <folder> [--baseline]`.

For every BOQ file in the folder it reads the file with the T1 parser and compares the lines with `<file>.expected.json` (the lines an
engineer approved: `{"lines": [{"boq_item_no", "quantity", "unit_text"}], "source": "engineer"}`). It prints and stores a report with the
sample size, the parser version and the accuracy. `--baseline` writes an expected file from the parser's own result and marks it
`"source": "baseline"`: that only guards against regressions, it is NOT an engineer-approved set and the report says so.

Only the code part of T1 is measured (spreadsheets). Model steps (scans, ambiguous rows) are added when T1 reads PDFs."""

import json
import sys
import time
from pathlib import Path

from app.agents.departments.tender.boq_parser import BoqParser
from app.agents.departments.tender.boq_sheet import parse_boq
from app.agents.departments.tender.sheets import SheetError

KINDS = {".xlsx": "xlsx", ".xls": "xls", ".ods": "ods", ".csv": "csv"}


def _lines(path: Path, kind: str) -> list[dict]:
    sheet = parse_boq(path, kind)
    return [{"boq_item_no": ln.boq_item_no, "quantity": ln.qty, "unit_text": ln.unit_text} for ln in sheet.lines]


def compare(parsed: list[dict], expected: list[dict]) -> dict:
    """Line recall and precision by BOQ item number, and field accuracy over the lines found in both."""
    p, e = {x["boq_item_no"]: x for x in parsed}, {x["boq_item_no"]: x for x in expected}
    both = sorted(set(p) & set(e))
    qty_ok = sum(1 for k in both if p[k]["quantity"] == e[k]["quantity"])
    unit_ok = sum(1 for k in both if (p[k]["unit_text"] or "") == (e[k]["unit_text"] or ""))
    return {
        "expected": len(e), "parsed": len(p), "matched": len(both),
        "recall": len(both) / len(e) if e else None, "precision": len(both) / len(p) if p else None,
        "quantity_accuracy": qty_ok / len(both) if both else None, "unit_accuracy": unit_ok / len(both) if both else None,
        "missing": sorted(set(e) - set(p))[:20], "extra": sorted(set(p) - set(e))[:20],
    }


def run(folder: Path, baseline: bool = False) -> dict:
    files = sorted(f for f in folder.iterdir() if f.suffix.lower() in KINDS)
    samples = []
    for f in files:
        kind = KINDS[f.suffix.lower()]
        exp_path = f.with_name(f.name + ".expected.json")
        try:
            parsed = _lines(f, kind)
        except SheetError as e:
            samples.append({"file": f.name, "error": e.message})
            continue
        if baseline:
            exp_path.write_text(json.dumps({"source": "baseline", "lines": parsed}, ensure_ascii=False, indent=1))
        if not exp_path.exists():
            samples.append({"file": f.name, "error": "no expected file (run with --baseline to create a regression baseline)"})
            continue
        expected = json.loads(exp_path.read_text())
        samples.append({"file": f.name, "source": expected.get("source", "unknown"), **compare(parsed, expected["lines"])})
    scored = [s for s in samples if "recall" in s]
    return {
        "agent": BoqParser.slug, "prompt_version": BoqParser.prompt_version, "model": None,  # spreadsheets are read by code
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "sample_size": len(scored),
        "engineer_approved_samples": sum(1 for s in scored if s["source"] == "engineer"),
        "note": ("No engineer-approved sample yet: these numbers only guard against regressions." if not any(s["source"] == "engineer" for s in scored)
                 else "Accuracy over the engineer-approved samples."),
        "samples": samples,
    }


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if argv and argv[0] == "tender.pipeline":
        from app import eval_pipeline
        return eval_pipeline.main(argv)
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2 or args[0] != BoqParser.slug:
        print("usage: python -m app.eval tender.boq_parser <folder> [--baseline]  |  tender.pipeline <folder> --user U --password-file F")
        return 1
    report = run(Path(args[1]), baseline="--baseline" in argv)
    out = Path(__file__).resolve().parents[2] / ".run" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{BoqParser.slug}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"{report['note']}  samples: {report['sample_size']} (engineer-approved: {report['engineer_approved_samples']})")
    for s in report["samples"]:
        if "recall" in s:
            print(f"  {s['file']}: recall {s['recall']:.1%}, precision {s['precision']:.1%}, quantity {s['quantity_accuracy']:.1%}, "
                  f"unit {s['unit_accuracy']:.1%} ({s['matched']}/{s['expected']} lines, source: {s['source']})")
        else:
            print(f"  {s['file']}: {s['error']}")
    print("report:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
