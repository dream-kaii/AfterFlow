import numpy as np
import pytest
from langchain_core.runnables import RunnableLambda

from scripts.ch10 import corpus_lib, inference_lib, prelabel


def test_conflicting_or_failed_labels_are_quarantined():
    rows = [
        {"text": "开专票报销", "labels": ["发票", "优惠活动"]},
        {"text": "猫窝买大了想退", "labels": ["尺码", "退换货"]},
        {"text": "付款失败", "labels": ["支付"]},
    ]
    accepted, rejected = corpus_lib.reconcile_labels(
        rows, [["发票"], ["退换货", "尺码"], []])
    assert [r["text"] for r in accepted] == ["猫窝买大了想退"]
    assert accepted[0]["label_review_source"] == "model_agreement"
    assert accepted[0]["human_reviewed"] is False
    assert [r["text"] for r in rejected] == ["开专票报销", "付款失败"]
    assert rejected[0]["labels"] == ["发票", "优惠活动"]
    assert rejected[0]["reviewed_labels"] == ["发票"]
    assert rows[1]["labels"] == ["尺码", "退换货"]


def test_reconcile_rejects_misaligned_results():
    with pytest.raises(ValueError):
        corpus_lib.reconcile_labels([{"text": "开发票", "labels": ["发票"]}], [])


@pytest.mark.asyncio
async def test_failed_label_call_is_not_a_successful_other_label(monkeypatch):
    class BrokenModel:
        def with_structured_output(self, schema):
            async def fail(_):
                raise RuntimeError("test upstream unavailable")
            return RunnableLambda(fail)
    monkeypatch.setattr(prelabel, "get_chat_model", lambda: BrokenModel())
    assert await prelabel.prelabel_one("快递到哪了") == []


def test_threshold_scan_uses_serving_fallback_and_counts_extra_labels():
    # 第一个问题低分但最大值仍为正确类；0.30会多打第二条的两个标签。
    probs = np.array([[0.20, 0.10, 0.05], [0.80, 0.40, 0.35]])
    gold = np.array([[1, 0, 0], [1, 0, 0]])
    scan = inference_lib.scan_thresholds(probs, gold)
    assert scan[0]["threshold"] == 0.30
    assert (scan[0]["tp"], scan[0]["fp"], scan[0]["fn"]) == (2, 2, 0)
    assert scan[0]["micro_f1"] == pytest.approx(2/3)
    best = max(scan, key=lambda row: row["micro_f1"])
    assert best["threshold"] == 0.45
    assert best["micro_f1"] == 1.0


def test_holdout_near_copies_are_removed_from_training():
    heldout = [{"text": "猫砂盆已经到了但一直不转，怎么申请维修呢"}]
    samples = [
        {"text": "猫砂盆已经到了但一直不转，怎么申请维修呀", "labels": ["保修维修"]},
        {"text": "积分怎么兑换", "labels": ["会员积分"]},
    ]
    kept, removed = corpus_lib.exclude_near_duplicates(samples, heldout)
    assert [r["text"] for r in kept] == ["积分怎么兑换"]
    assert len(removed) == 1
    assert removed[0]["matched_text"] == heldout[0]["text"]
    assert removed[0]["similarity"] >= 0.9
