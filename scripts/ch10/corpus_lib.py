# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch10 数据流水线纯函数:脱敏、去重、分层划分。不碰网络与 DB,可单测。"""
from difflib import SequenceMatcher
import random
import re

from app.core.taxonomy import LABEL2ID

_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")   # 前后不能还是数字:防止咬掉长单号的子串
_LONG_DIGITS = re.compile(r"\d{10,}")            # 订单号/运单号一类长数字串
_WX_QQ = re.compile(r"(微信|weixin|wx|QQ|qq)[号:: ]*[A-Za-z0-9_-]{5,}\s?")


def desensitize(text: str) -> str:
    """脱敏:手机号 → [手机号],长数字单号 → [单号],微信/QQ 号 → 前缀+[账号]。
    商品型号(如 MH-LP100,字母开头短串)不匹配上述模式,不受影响。"""
    text = _PHONE.sub("[手机号]", text)
    text = _LONG_DIGITS.sub("[单号]", text)
    text = _WX_QQ.sub(lambda m: m.group(1) + "[账号]", text)
    return text


def dedupe(samples: list[dict]) -> list[dict]:
    """按 text 精确去重,保序取首见;顺带 strip 掉首尾空白。"""
    seen: set[str] = set()
    out: list[dict] = []
    for s in samples:
        t = s["text"].strip()
        if t and t not in seen:
            seen.add(t)
            out.append({**s, "text": t})
    return out


def split_dataset(samples: list[dict], seed: int = 42) -> tuple[list, list, list]:
    """80/10/10 分层划分:按标签组合分层;组合样本 <10 条的并进其 label id 最小
    标签的单标签层,保证小类目不至于在验证/测试里绝迹。层内 <3 条全给训练集。"""
    rng = random.Random(seed)
    combos: dict[tuple, list[dict]] = {}
    for s in samples:
        key = tuple(sorted(s["labels"], key=LABEL2ID.get))
        combos.setdefault(key, []).append(s)
    strata: dict[tuple, list[dict]] = {}
    for key, items in combos.items():
        target = key if len(items) >= 10 else (min(key, key=LABEL2ID.get),)
        strata.setdefault(target, []).extend(items)
    train: list[dict] = []
    val: list[dict] = []
    test: list[dict] = []
    for key in sorted(strata):            # 排序保证确定性
        items = strata[key]
        rng.shuffle(items)
        n = len(items)
        n_test = max(1, round(n * 0.1)) if n >= 3 else 0
        n_val = max(1, round(n * 0.1)) if n >= 3 else 0
        test.extend(items[:n_test])
        val.extend(items[n_test:n_test + n_val])
        train.extend(items[n_test + n_val:])
    return train, val, test


def reconcile_labels(samples: list[dict], reviewed: list[list[str]]) -> tuple[list, list]:
    """只放行两次标签集合一致的弱标注，分歧/失败保留原始数据隔离；不冒充人工金标。"""
    accepted, rejected = [], []
    for sample, labels in zip(samples, reviewed, strict=True):
        original = sample["labels"]
        valid = bool(original) and bool(labels) and all(
            name in LABEL2ID for name in original + labels)
        agrees = valid and set(original) == set(labels)
        row = {**sample, "reviewed_labels": list(labels), "human_reviewed": False,
               "label_review_source": "model_agreement" if agrees else "model_disagreement"}
        (accepted if agrees else rejected).append(row)
    return accepted, rejected


def exclude_near_duplicates(samples: list[dict], heldout: list[dict], threshold: float = 0.9) -> tuple[list, list]:
    """按字符相似度剔除跨集合近似复制；不读取标签，不等同于语义去重。"""
    kept, removed = [], []
    references = [row["text"].strip() for row in heldout]
    for sample in samples:
        text = sample["text"].strip()
        best, matched = 0.0, ""
        for ref in references:
            matcher = SequenceMatcher(None, text, ref, autojunk=False)
            if matcher.quick_ratio() < threshold:
                continue
            score = matcher.ratio()
            if score > best:
                best, matched = score, ref
        if best >= threshold:
            removed.append({**sample, "matched_text": matched, "similarity": best})
        else:
            kept.append(sample)
    return kept, removed
