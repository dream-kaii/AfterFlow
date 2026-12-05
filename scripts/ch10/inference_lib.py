# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch10 推理纯函数:阈值应用与空标签兜底。evaluate 与 serve 共用,行为不许分叉。
轻依赖(仅 numpy),serve 的 ONNX 轻运行时可安全 import。"""
import numpy as np


def apply_threshold(probs: np.ndarray, threshold: float) -> np.ndarray:
    """sigmoid 概率 → 0/1 多标签矩阵:过线即命中;某行全不过线取最高分兜底,不产出空标签。"""
    preds = (probs >= threshold).astype(int)
    for r in range(len(preds)):
        if preds[r].sum() == 0:
            preds[r][probs[r].argmax()] = 1
    return preds


def scan_thresholds(probs: np.ndarray, gold: np.ndarray) -> list[dict]:
    """固定九候选线，使用与部署相同的空标签兜底；只传验证集。"""
    if probs.ndim != 2 or probs.shape != gold.shape or not len(probs):
        raise ValueError("概率与标准标签须为等形状的非空二维矩阵")
    scan = []
    for i in range(9):
        threshold = round(0.30 + i * 0.05, 2)
        pred = apply_threshold(probs, threshold).astype(bool)
        truth = gold.astype(bool)
        tp = int((pred & truth).sum())
        fp = int((pred & ~truth).sum())
        fn = int((~pred & truth).sum())
        denominator = 2 * tp + fp + fn
        scan.append({"threshold": threshold, "micro_f1": 2*tp/denominator if denominator else 0.0,
                     "tp": tp, "fp": fp, "fn": fn})
    return scan
