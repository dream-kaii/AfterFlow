# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""ch10 数据集:分层划分 80/10/10 + 训练集增强(同义词替换/句式微调)。
增强只扩训练集——验证/测试是考题,不许照练习题变。运行:make ch10-dataset(需聊天上游)。"""
import asyncio
import hashlib
import json
import pathlib

from app.core.llm import get_chat_model
from app.core.taxonomy import TOPIC_NAMES
from scripts.ch10.corpus_lib import dedupe, exclude_near_duplicates, split_dataset

SRC = pathlib.Path("data/ch10/corpus_labeled.jsonl")
OUT = pathlib.Path("data/ch10/dataset")
# 第一版评估翻车的定向补数:光杆「买大了想退」类短句(无商品名/无「尺码」字眼)
# 训练覆盖不足,尺码打不出来;只补训练集,考题不动
SUPPLEMENT = pathlib.Path(__file__).parent / "supplement_sizefit.jsonl"

AUGMENT_PROMPT = """把下面这句电商客服用户问题改写一个变体:换同义词、微调句式(比如改成「我想问一下……」的口气),
不改原意、不增删诉求。只输出改写后的句子。

{text}"""


async def augment(samples: list[dict], concurrency: int = 8) -> list[dict]:
    model = get_chat_model()
    sem = asyncio.Semaphore(concurrency)

    async def one(s: dict) -> dict | None:
        async with sem:
            try:
                r = await model.ainvoke(AUGMENT_PROMPT.format(text=s["text"]))
                t = r.content.strip()
            except Exception as e:
                print(f"[augment] 改写失败,丢弃该变体: {s['text'][:30]}… ({type(e).__name__})")
                return None
        return {"text": t, "labels": s["labels"], "origin": "augmented"} if t else None

    outs = await asyncio.gather(*[one(s) for s in samples])
    return [o for o in outs if o]


def _dump(path: pathlib.Path, samples: list[dict]) -> None:
    path.write_text("\n".join(
        json.dumps({"text": s["text"], "labels": s["labels"]}, ensure_ascii=False)
        for s in samples), encoding="utf-8")


def _dist(name: str, samples: list[dict]) -> None:
    counts = {n: 0 for n in TOPIC_NAMES}
    for s in samples:
        for lb in s["labels"]:
            counts[lb] += 1
    print(f"{name}({len(samples)} 条): " + " ".join(f"{k}={v}" for k, v in counts.items()))


async def main() -> None:
    samples = [json.loads(l) for l in SRC.read_text(encoding="utf-8").splitlines() if l.strip()]
    train, val, test = split_dataset(samples)
    # 在训练前固定测试集；从验证/训练侧清除跨集合的近似复制，阈值不随成绩调整。
    val, removed_val = exclude_near_duplicates(val, test)
    train, removed_train = exclude_near_duplicates(train, val + test)
    aug = await augment(train)
    seen = {s["text"] for s in samples}          # 变体撞上任何原句(含考题)就丢弃
    safe_aug, removed_aug = exclude_near_duplicates(
        [a for a in aug if a["text"] not in seen], val + test)
    train = train + safe_aug
    if SUPPLEMENT.exists():                       # 定向补数只进训练集
        sup = [json.loads(l) for l in SUPPLEMENT.read_text(encoding="utf-8").splitlines()
               if l.strip()]
        train = train + [{**s, "origin": "supplement"} for s in sup
                         if s["text"] not in seen]
    train, removed_final = exclude_near_duplicates(dedupe(train), val + test)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, ds in (("train", train), ("val", val), ("test", test)):
        _dump(OUT / f"{name}.jsonl", ds)
        _dist(name, ds)
    report = {"seed": 42, "near_copy_character_similarity_threshold": 0.9,
              "human_reviewed": False, "note": "模型弱标注的合成/本机演示语料，不是生产用户独立人工金标",
              "sizes": {"train": len(train), "val": len(val), "test": len(test)},
              "removed": {"val": len(removed_val), "train": len(removed_train),
                          "augmented": len(removed_aug), "final": len(removed_final)},
              "sha256": {name: hashlib.sha256((OUT / f"{name}.jsonl").read_bytes()).hexdigest()
                         for name in ("train", "val", "test")}}
    (OUT / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "removed_near_copies.jsonl").write_text("\n".join(
        json.dumps({**r, "stage": stage}, ensure_ascii=False)
        for stage, rows in (("val", removed_val), ("train", removed_train),
                            ("augmented", removed_aug), ("final", removed_final)) for r in rows), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
