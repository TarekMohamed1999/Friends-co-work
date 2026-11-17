import json

from openpyxl import Workbook

from app import eval as ev


def make(tmp_path, rows):
    book = Workbook()
    ws = book.active
    ws.title = "BOQ"
    ws.append(["م", "بيان الاعمال", "الوحدة", "الكمية"])
    for r in rows:
        ws.append(r)
    path = tmp_path / "a.xlsx"
    book.save(path)
    return path


ROWS = [[None, "أولا : أعمال", None, None], [1, "حفر", "م3", 100], [2, "ردم", "م3", 50]]


def test_compare_counts_recall_precision_and_field_accuracy():
    parsed = [{"boq_item_no": "1.1", "quantity": 100.0, "unit_text": "م3"}, {"boq_item_no": "1.2", "quantity": 51.0, "unit_text": "م2"},
              {"boq_item_no": "1.9", "quantity": 1.0, "unit_text": "م3"}]
    expected = [{"boq_item_no": "1.1", "quantity": 100.0, "unit_text": "م3"}, {"boq_item_no": "1.2", "quantity": 50.0, "unit_text": "م3"},
                {"boq_item_no": "1.3", "quantity": 5.0, "unit_text": "م3"}, {"boq_item_no": "1.4", "quantity": 5.0, "unit_text": "م3"}]
    r = ev.compare(parsed, expected)
    assert (r["matched"], r["recall"], r["precision"]) == (2, 0.5, 2 / 3)
    assert r["quantity_accuracy"] == 0.5 and r["unit_accuracy"] == 0.5
    assert r["missing"] == ["1.3", "1.4"] and r["extra"] == ["1.9"]


def test_baseline_then_regression_run_and_it_says_it_is_not_an_engineer_set(tmp_path):
    make(tmp_path, ROWS)
    first = ev.run(tmp_path, baseline=True)
    assert first["sample_size"] == 1 and first["engineer_approved_samples"] == 0 and "No engineer-approved sample" in first["note"]
    assert (tmp_path / "a.xlsx.expected.json").exists()
    again = ev.run(tmp_path)
    assert again["samples"][0]["recall"] == 1.0 and again["samples"][0]["source"] == "baseline"


def test_an_engineer_approved_file_is_counted_and_a_regression_shows(tmp_path):
    make(tmp_path, ROWS)
    (tmp_path / "a.xlsx.expected.json").write_text(json.dumps({"source": "engineer", "lines": [
        {"boq_item_no": "1.1", "quantity": 100.0, "unit_text": "م3"}, {"boq_item_no": "1.2", "quantity": 55.0, "unit_text": "م3"}]}))
    rep = ev.run(tmp_path)
    assert rep["engineer_approved_samples"] == 1 and rep["note"] == "Accuracy over the engineer-approved samples."
    assert rep["samples"][0]["quantity_accuracy"] == 0.5


def test_files_without_an_expected_set_or_that_cannot_be_read_are_listed_not_scored(tmp_path):
    make(tmp_path, ROWS)
    Workbook().save(tmp_path / "empty.xlsx")
    rep = ev.run(tmp_path)
    errors = {s["file"]: s["error"] for s in rep["samples"] if "error" in s}
    assert "no expected file" in errors["a.xlsx"] and "No sheet with a BOQ header" in errors["empty.xlsx"] and rep["sample_size"] == 0


def test_cli_usage_message(capsys):
    assert ev.main(["wrong.agent", "x"]) == 1
    assert "usage" in capsys.readouterr().out


def test_pipeline_report_numbers_and_template_accuracy():
    from app import eval_pipeline as ep
    pkg = {"counts": {"lines": 4, "matched": 3}, "steps": [{"agent": "tender.boq_parser", "status": "done", "run_id": "a"}, {"agent": "tender.pricing", "status": "left_out", "run_id": None, "message": "no"}]}
    s = ep.summarise(pkg, {"a": {"cost_usd": "0.02", "model_id": "m"}}, 12.34, 2)
    assert s["cost_usd"] == 0.02 and s["cost_per_line_usd"] == 0.005 and s["seconds"] == 12.3 and s["questions_auto_answered"] == 2
    assert s["steps"][1]["status"] == "left_out"
    acc = ep.template_accuracy([{"boq_item_no": "1", "template": "A"}, {"boq_item_no": "2", "template": "X"}, {"boq_item_no": "3", "template": None}], {"1": "A", "2": "B", "3": "C"})
    assert (acc["correct"], acc["accuracy"], acc["wrong"], acc["not_matched"]) == (1, 1 / 3, ["2"], ["3"])
