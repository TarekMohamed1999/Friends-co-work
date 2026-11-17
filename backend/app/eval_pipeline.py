"""Golden-set run of the whole BOQ-to-Tender pipeline (doc 05 C27; Q20, Q25): `python -m app.eval tender.pipeline <folder> --user U --password-file F [--server URL]`.

For every BOQ file in the folder it signs in as a test user, starts the `tender.boq_to_tender` agent through the API (so the real engine, models,
grants and ERP are used), answers each question with its first option (and counts them: an engineer would decide), and writes a report with the cost
and time per BOQ and per line, what each step produced, the models and prompt versions, and, where `<file>.expected.json` has
`"templates": {"<boq_item_no>": "<template>"}` approved by an engineer, how many lines got that template. Without it the numbers only describe the run
and the report says so. Nothing is written to the ERP: the agents only propose, and this runner never approves."""

import json
import sys
import time
from pathlib import Path

import httpx

SLUG = "tender.boq_to_tender"
SUFFIXES = {".xlsx", ".xls", ".ods", ".csv", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
DONE = ("completed", "awaiting_approval", "failed", "blocked", "cancelled")


def template_accuracy(t2_lines: list[dict], expected: dict[str, str]) -> dict:
    """How many of the engineer's lines got the engineer's template."""
    got = {str(x["boq_item_no"]): x.get("template") for x in t2_lines}
    right = sum(1 for k, v in expected.items() if got.get(k) == v)
    return {"expected": len(expected), "correct": right, "accuracy": right / len(expected) if expected else None,
            "wrong": sorted(k for k, v in expected.items() if got.get(k) not in (None, v))[:20], "not_matched": sorted(k for k in expected if not got.get(k))[:20]}


def summarise(package: dict, runs: dict[str, dict], seconds: float, questions: int) -> dict:
    """The numbers of one BOQ from the package output and its child runs (each `{cost_usd, model_id, status, output}`)."""
    counts = package.get("counts", {})
    steps = []
    for s in package.get("steps", []):
        r = runs.get(s.get("run_id") or "", {})
        steps.append({"agent": s["agent"], "status": s["status"], "cost_usd": float(r.get("cost_usd") or 0), "model": r.get("model_id"), "message": s.get("message")})
    total = sum(x["cost_usd"] for x in steps)
    lines = counts.get("lines") or 0
    return {"counts": counts, "steps": steps, "cost_usd": round(total, 6), "cost_per_line_usd": round(total / lines, 6) if lines else None,
            "seconds": round(seconds, 1), "questions_auto_answered": questions}


def _wait(c: httpx.Client, rid: str, csrf: dict, auto: list[int]) -> dict:
    for _ in range(3600):
        s = c.get(f"/api/v1/runs/{rid}").json()
        if s["status"] == "awaiting_input" and s.get("question"):
            q = s["question"]
            pick = q["options"][0]["value"] if q.get("options") else "1"
            c.post(f"/api/v1/runs/{rid}/answer", headers=csrf, json={"option": pick} if q.get("options") else {"text": pick})
            auto[0] += 1
        elif s["status"] in DONE:
            return s
        time.sleep(1)
    raise TimeoutError(rid)


def run(folder: Path, server: str, user: str, password: str) -> dict:
    c = httpx.Client(base_url=server, timeout=300)
    login = c.post("/api/v1/auth/login", json={"usr": user, "pwd": password})
    login.raise_for_status()
    csrf = {"X-CW-CSRF": login.json()["csrf"]}
    samples = []
    for f in sorted(p for p in folder.iterdir() if p.suffix.lower() in SUFFIXES):
        t0, auto = time.time(), [0]
        r = c.post(f"/api/v1/agents/{SLUG}/runs", headers=csrf, files={"file": (f.name, f.read_bytes(), "application/octet-stream")})
        if r.status_code != 202:
            samples.append({"file": f.name, "error": r.text[:200]})
            continue
        rid = r.json()["id"]
        top = _wait(c, rid, csrf, auto)
        if not top.get("output"):
            samples.append({"file": f.name, "error": (top.get("error") or {}).get("message", top["status"])})
            continue
        runs = {s["run_id"]: c.get(f"/api/v1/runs/{s['run_id']}").json() for s in top["output"]["steps"] if s.get("run_id")}
        sample = {"file": f.name, **summarise(top["output"], runs, time.time() - t0, auto[0])}
        sample["parent_cost_usd"] = float(top.get("cost_usd") or 0)
        exp = f.with_name(f.name + ".expected.json")
        if exp.exists():
            data = json.loads(exp.read_text())
            if data.get("templates"):
                t2 = next((x for x in runs.values() if (x.get("output") or {}).get("templates") is not None and "lines" in (x.get("output") or {})
                           and x["output"]["lines"] and "template" in x["output"]["lines"][0]), None)
                sample["templates"] = {"source": data.get("source", "unknown"), **template_accuracy((t2 or {}).get("output", {}).get("lines", []), data["templates"])}
        samples.append(sample)
    scored = [s for s in samples if "cost_usd" in s]
    approved = [s for s in scored if (s.get("templates") or {}).get("source") == "engineer"]
    return {
        "agent": SLUG, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "sample_size": len(scored), "engineer_approved_samples": len(approved),
        "note": ("Accuracy is over engineer-approved samples." if approved else "No engineer-approved sample yet: these numbers describe cost, time and flow, not accuracy."),
        "total_cost_usd": round(sum(s["cost_usd"] for s in scored), 6), "samples": samples,
    }


def main(argv: list[str]) -> int:
    opts = {argv[i]: argv[i + 1] for i in range(len(argv) - 1) if argv[i].startswith("--")}
    args = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or not argv[i - 1].startswith("--"))]
    if len(args) != 2 or "--user" not in opts or "--password-file" not in opts:
        print("usage: python -m app.eval tender.pipeline <folder> --user U --password-file F [--server http://127.0.0.1:8200]")
        return 1
    report = run(Path(args[1]), opts.get("--server", "http://127.0.0.1:8200"), opts["--user"], Path(opts["--password-file"]).read_text().strip())
    out = Path(__file__).resolve().parents[2] / ".run" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{SLUG}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(report["note"])
    for s in report["samples"]:
        if "cost_usd" in s:
            print(f"  {s['file']}: {s['counts'].get('lines', 0)} lines, ${s['cost_usd']:.4f} (${s['cost_per_line_usd'] or 0:.4f}/line), {s['seconds']}s, {s['questions_auto_answered']} questions auto-answered")
        else:
            print(f"  {s['file']}: {s['error']}")
    print("total cost: $%.4f" % report["total_cost_usd"], "report:", path)
    return 0
