"""知识闸门测量与人工审核材料；不改业务代码、阈值或标签。

运行：python -m scripts.eval_quality --run-dir data/evaluations/<本轮目录>
人工填写 human_review.csv 后：同命令加 --review-only（不会调用模型）。
"""
import argparse
import asyncio
import csv
import hashlib
import json
import random
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def now():
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def gate_metrics(rows, exclude_ids=()):
    selected = [r for r in rows if r["id"] not in exclude_ids]
    valid = [r for r in selected if r["status"] == "ok"]
    out = {"completed": len(selected), "technical_errors": len(selected) - len(valid)}
    for stage, field in [("score", "score_pass"), ("final", "final_pass")]:
        yes = [r for r in valid if not r["should_refuse"]]
        no = [r for r in valid if r["should_refuse"]]
        missed = [r["id"] for r in yes if not r[field]]
        leaked = [r["id"] for r in no if r[field]]
        out[stage] = {"answerable_total": len(yes), "unanswerable_total": len(no),
                      "false_rejects": len(missed), "false_accepts": len(leaked),
                      "false_reject_rate": len(missed) / len(yes) if yes else None,
                      "false_accept_rate": len(leaked) / len(no) if no else None,
                      "false_reject_ids": missed, "false_accept_ids": leaked}
    return out


def human_review_metrics(rows):
    random_rows = [r for r in rows if r["kind"] == "random" and r.get("answered", True)]
    valid = [r for r in random_rows if r.get("review_source") == "human"
             and str(r.get("reviewer", "")).strip()
             and r.get("verdict") in {"grounded", "hallucination"}]
    bad = sum(r["verdict"] == "hallucination" for r in valid)
    return {"human_reviewed": len(valid), "hallucinations": bad,
            "hallucination_rate": bad / len(valid) if valid else None,
            "provisional": not random_rows or len(valid) != len(random_rows),
            "pending_or_unusable": len(random_rows) - len(valid),
            "targeted_cases": sum(r["kind"] == "targeted" for r in rows),
            "not_answered": sum(r["kind"] == "random" and not r.get("answered", True) for r in rows)}


def select_review_ids(samples, per_bucket=6, seed=20261119):
    rng = random.Random(seed)
    ids = []
    for bucket in ["A_policy", "B_model", "C_colloquial", "E_multi"]:
        pool = sorted(s["id"] for s in samples if s["bucket"] == bucket)
        ids.extend(rng.sample(pool, min(per_bucket, len(pool))))
    rng.shuffle(ids)
    return ids


def export_review(directory, rows, random_ids):
    by_id = {r["id"]: r for r in rows}
    selected = random_ids + [s for s in ["A28", "C44"] if s not in random_ids]
    previous = {}
    csv_path = directory / "human_review.csv"
    if csv_path.exists():
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            previous = {r["review_id"]: r for r in csv.DictReader(f)}
    entries, markdown, answers = [], [], []
    for i, sid in enumerate(selected, 1):
        r = by_id.get(sid)
        if not r:
            continue
        rid = f"R{i:02d}"
        answered = bool(r.get("review_answer"))
        entry = {"review_id": rid, "kind": "random" if sid in random_ids else "targeted",
                 "verdict": "pending", "reviewer": "", "review_source": "", "note": ""}
        prior = previous.get(rid, {})
        entry.update({key: prior[key] for key in ["verdict", "reviewer", "review_source", "note"] if key in prior})
        entries.append(entry)
        answers.append({**entry, "answered": answered, "sample_id": sid})
        markdown.extend([f"## {rid}", "", f"用户问题：{r['query']}", "", "### 待审核回答", "",
                         r.get("review_answer") or "本题未生成回答：闸门拦截或生成失败，不计入已作答幻觉率。", "", "### 当次证据", ""])
        for cite in r.get("citations") or r.get("retrieved_snapshot") or []:
            markdown.extend([f"**[{cite.get('n', '')}] {cite.get('section_path', '')}**", "",
                             str(cite.get("question", "")), "", str(cite.get("answer", "")), ""])
        markdown.extend(["审核：grounded（有据） / hallucination（含无据事实） / uncertain（待核对）", "", "---", ""])
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["review_id", "kind", "verdict", "reviewer", "review_source", "note"])
        writer.writeheader(); writer.writerows(entries)
    intro = """# 人工复检材料

请逐题检查“回答中的具体事实是否被当次证据支持”，不要只检查结论听起来是否合理。
重点检查：数值、适用条件、责任方、时间起点；不把合理拒答和普通礼貌用语判为幻觉。

本材料隐藏模型评分，回答和证据均来自本次调用。没有预填审核结果。
在 human_review.csv 中填 verdict、reviewer（可写“本人”）、review_source=human，理由填 note。
拿不准填 uncertain，不强行记成正确；未回答题不计入已作答幻觉率。
random 为固定种子的分层随机样本；targeted 为已知问题复查，只单列，不混入随机幻觉率。
初始人工幻觉率为“未评”，不是 0%。所有题填完后再运行 --review-only 更新统计。

"""
    (directory / "human_review.md").write_text(intro + "\n".join(markdown), encoding="utf-8")
    write_json(directory / "human_review_status.json", human_review_metrics(answers))
    write_json(directory / "review_mapping.json", answers)


async def run(args):
    from langchain_core.messages import HumanMessage
    from sqlalchemy import text
    from app.config import settings
    from app.core.llm import get_chat_model
    from app.core.prompts import RAG_ANSWER_PROMPT
    from app.db.base import engine
    from app.graph.nodes import retrieve_knowledge

    assert settings.mewhelp_mode == "live", "只允许真实服务模式"
    directory = Path(args.run_dir); directory.mkdir(parents=True, exist_ok=True)
    dataset = Path("tests/data/eval_ch04.jsonl")
    samples = [json.loads(s) for s in dataset.read_text().splitlines() if s.strip()]
    random_ids = select_review_ids(samples, args.review_per_bucket, args.seed)
    review_ids = set(random_ids) | {"A28", "C44"}
    async with engine.connect() as conn:
        chunks = [dict(r) for r in (await conn.execute(text(
            "SELECT id,questions,answer,section_path,vectorize_status FROM knowledge_chunks ORDER BY id"))).mappings()]
    assert all(r["vectorize_status"] == "done" for r in chunks), "有未完成向量化的知识块"
    kb_hash = hashlib.sha256(json.dumps(chunks, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    identity = {"dataset_sha256": sha256(dataset), "knowledge_sha256": kb_hash,
                "model": settings.chat_model, "evidence_threshold": settings.evidence_confidence_threshold,
                "code_sha256": {p: sha256(p) for p in ["app/graph/nodes.py", "app/core/prompts.py", "app/core/confidence.py", "app/core/selfcheck.py", "app/core/query_understanding.py", "app/core/retrieval.py"]},
                "random_review_ids": random_ids}
    meta_path = directory / "quality_meta.json"
    if meta_path.exists():
        assert json.loads(meta_path.read_text())["identity"] == identity, "本轮配置或资料改变，请使用新目录，不能混合统计"
    else:
        write_json(meta_path, {"started_at": now(), "identity": identity,
            "scope": "真实 retrieve_knowledge 节点离线重放：含归一化、检索、重排、四信号闸及模型自评；非完整网页端到端。审核答案走原离线RAG生成提示。",
            "samples": len(samples), "knowledge_chunks": len(chunks), "concurrency": args.concurrency,
            "seed": args.seed, "review_per_bucket": args.review_per_bucket,
            "label_disputes": {"D3": "申请时填写邮寄地址与发出后面单改寄未区分；主表沿用原标签，另给剔除此题的敏感性统计。"}})
    path = directory / "gate_rows.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    done = {r["id"] for r in rows}
    sem = asyncio.Semaphore(args.concurrency)

    async def one(s):
        async with sem:
            start = time.perf_counter()
            row = {"id": s["id"], "query": s["query"], "bucket": s["bucket"], "should_refuse": s["should_refuse"]}
            try:
                out = await asyncio.wait_for(retrieve_knowledge({"messages": [HumanMessage(s["query"])]}), 120)
                row.update(out)
                row["score_pass"] = out["evidence_confidence"] >= settings.evidence_confidence_threshold
                row["final_pass"] = bool(out["evidence_strong"])
                row["status"] = "error" if out.get("trace", {}).get("self_check") == "证据自评失败" else "ok"
                row["gate_seconds"] = round(time.perf_counter() - start, 3)
                if row["id"] in review_ids and row["status"] == "ok" and row["final_pass"]:
                    try:
                        answer = await asyncio.wait_for((RAG_ANSWER_PROMPT | get_chat_model()).ainvoke(
                            {"query": s["query"], "evidence": out["evidence"]}), 60)
                        row["review_answer"] = answer.content if isinstance(answer.content, str) else str(answer.content)
                        row["answer_usage"] = answer.usage_metadata
                    except Exception as exc:
                        row["review_error"] = type(exc).__name__
            except Exception as exc:
                row.update(status="error", error_type=type(exc).__name__)
            row["seconds"] = round(time.perf_counter() - start, 3)
            return row

    try:
        tasks = [asyncio.create_task(one(s)) for s in samples if s["id"] not in done]
        for task in asyncio.as_completed(tasks):
            row = await task; rows.append(row)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"[{len(rows)}/{len(samples)}] {row['id']} {row['status']} score={row.get('score_pass')} final={row.get('final_pass')} {row['seconds']}s", flush=True)
            if len(rows) % 10 == 0:
                write_json(directory / "gate_metrics.json", {"completed_at": now(), "provisional": len(rows) != len(samples),
                    "original_labels": gate_metrics(rows), "excluding_disputed_D3": gate_metrics(rows, {"D3"})})
        write_json(directory / "gate_metrics.json", {"completed_at": now(), "provisional": len(rows) != len(samples),
            "original_labels": gate_metrics(rows), "excluding_disputed_D3": gate_metrics(rows, {"D3"})})
        export_review(directory, rows, random_ids)
        print("知识闸门完成；人工复检待用户填写：", directory / "human_review.md", flush=True)
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--concurrency", type=int, default=3, choices=range(1, 6))
    parser.add_argument("--review-per-bucket", type=int, default=6)
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--review-only", action="store_true")
    args = parser.parse_args()
    if args.review_only:
        directory = Path(args.run_dir)
        meta = json.loads((directory / "quality_meta.json").read_text())
        rows = [json.loads(s) for s in (directory / "gate_rows.jsonl").read_text().splitlines()]
        export_review(directory, rows, meta["identity"]["random_review_ids"])
        print((directory / "human_review_status.json").read_text())
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
