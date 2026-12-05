"""评测计数口径：不把缺测、机器意见或定向坏例算成人工统计。"""
import csv
import json

from scripts.eval_quality import export_review, gate_metrics, human_review_metrics, select_review_ids
from scripts.eval_memory_retention import score_facts


def test_gate_metrics_use_separate_denominators_and_exclude_errors():
    rows = [
        {"id": "A1", "should_refuse": False, "status": "ok", "score_pass": True, "final_pass": True},
        {"id": "A2", "should_refuse": False, "status": "ok", "score_pass": True, "final_pass": False},
        {"id": "D1", "should_refuse": True, "status": "ok", "score_pass": True, "final_pass": True},
        {"id": "D2", "should_refuse": True, "status": "ok", "score_pass": False, "final_pass": False},
        {"id": "D3", "should_refuse": True, "status": "error"},
    ]
    result = gate_metrics(rows)
    assert result["technical_errors"] == 1
    assert result["final"]["false_accept_rate"] == .5
    assert result["final"]["false_reject_rate"] == .5
    assert result["score"]["false_reject_rate"] == 0
    assert result["final"]["answerable_total"] == 2
    assert result["final"]["unanswerable_total"] == 2
    assert gate_metrics([])["final"]["false_accept_rate"] is None


def test_disputed_rows_are_not_silently_relabelled():
    rows = [{"id": "D3", "should_refuse": True, "status": "ok", "score_pass": True, "final_pass": True}]
    assert gate_metrics(rows)["final"]["false_accept_rate"] == 1
    assert gate_metrics(rows, exclude_ids={"D3"})["final"]["false_accept_rate"] is None
    assert rows[0]["should_refuse"] is True


def test_human_review_requires_real_review_and_keeps_targeted_cases_separate():
    rows = [
        {"kind": "random", "verdict": "grounded", "reviewer": "本人", "review_source": "human"},
        {"kind": "random", "verdict": "hallucination", "reviewer": "本人", "review_source": "human"},
        {"kind": "targeted", "verdict": "hallucination", "reviewer": "本人", "review_source": "human"},
        {"kind": "random", "verdict": "grounded", "reviewer": "AI", "review_source": "model"},
        {"kind": "random", "verdict": "pending", "reviewer": "", "review_source": ""},
    ]
    result = human_review_metrics(rows)
    assert result["human_reviewed"] == 2
    assert result["hallucinations"] == 1
    assert result["hallucination_rate"] == .5
    assert result["pending_or_unusable"] == 2
    assert result["provisional"] is True
    assert result["targeted_cases"] == 1
    assert human_review_metrics([])["hallucination_rate"] is None


def test_review_sampling_is_reproducible_and_balanced():
    samples = [{"id": f"{bucket}{i}", "bucket": bucket, "should_refuse": False}
               for bucket in ["A_policy", "B_model", "C_colloquial", "E_multi"] for i in range(8)]
    samples.append({"id": "D1", "bucket": "D_absent", "should_refuse": True})
    ids = select_review_ids(samples, per_bucket=3, seed=20261119)
    assert ids == select_review_ids(samples, per_bucket=3, seed=20261119)
    assert len(ids) == 12 and "D1" not in ids
    assert all(sum(x.startswith(b) for x in ids) == 3 for b in ["A_policy", "B_model", "C_colloquial", "E_multi"])


def test_memory_scoring_checks_active_values_and_counts_missing_facts():
    facts = {"order_id": ["1001"], "phone": ["13900001002"], "resolution": ["补发立柱", "补寄立柱"]}
    result = score_facts({"order_id": "1001", "phone": "13900001001", "resolution": "补寄立柱"}, facts)
    assert result["retained"] == 2 and result["total"] == 3
    assert result["by_fact"]["phone"] is False
    assert score_facts({}, facts)["retained"] == 0


def test_memory_scoring_normalizes_equivalent_expressions_without_reversing_meaning():
    expected = {"contact_time": ["工作日18点到20点"],
                "issue": ["少了一根立柱"], "contact_method": ["只发短信"]}
    equivalent = {"contact_time": "工作日18-20点", "issue": "少一根立柱", "contact_method": "短信"}
    assert score_facts(equivalent, expected)["retained"] == 3
    assert score_facts({"contact_method": "只打电话，不要发短信"}, expected)["by_fact"]["contact_method"] is False
    assert score_facts({"contact_method": "电话或短信联系"}, expected)["by_fact"]["contact_method"] is False
    assert score_facts({"contact_time": "18点到20点"}, expected)["by_fact"]["contact_time"] is False


def test_review_import_preserves_sampling_design(tmp_path):
    path = tmp_path / "human_review.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["review_id", "kind", "verdict", "reviewer", "review_source", "note"])
        writer.writeheader()
        writer.writerow({"review_id": "R01", "kind": "targeted", "verdict": "grounded",
                         "reviewer": "本人", "review_source": "human", "note": "已审"})
    rows = [{"id": "A1", "query": "测试问题", "review_answer": "测试回答", "citations": []}]
    export_review(tmp_path, rows, ["A1"])
    mapping = json.loads((tmp_path / "review_mapping.json").read_text())
    assert mapping[0]["kind"] == "random"
    assert mapping[0]["verdict"] == "grounded"
