"""长对话合成历史回放：真实摘要、真实消息组装、真实模型回忆。

不是40轮逐轮真实客服响应测试；中间回复为合成夹具。数据写入带 evalmem 前缀的独立会话。
运行：python -m scripts.eval_memory_retention --run-dir data/evaluations/<本轮目录>
"""
import argparse
import asyncio
import json
import re
import time
from pathlib import Path

from scripts.eval_quality import now, sha256, write_json


def normalized(value):
    text = str(value or "")
    text = re.sub(r"(\d{1,2})(?:点|:00)?\s*[-—至到]\s*(\d{1,2})(?:点|:00)?",
                  r"\1到\2点", text)
    text = text.replace("少了一根", "少根").replace("少一根", "少根")
    return re.sub(r"[\s,，。:：\-—～~]", "", text).replace("至", "到").replace("市", "").casefold()


def score_facts(values, expected):
    by_fact = {}
    for key, aliases in expected.items():
        value = values.get(key) if isinstance(values, dict) else values
        actual = normalized(value)
        by_fact[key] = any(normalized(a) in actual for a in aliases)
        if key == "contact_method" and any("短信" in a for a in aliases):
            if re.search(r"(?:不要|不用|拒绝|不)(?:用|发|发送)?短信|电话(?:或|和|、)短信|短信(?:或|和|、)电话", actual):
                by_fact[key] = False
            elif actual == "短信" or "仅通过短信" in actual or "只通过短信" in actual:
                by_fact[key] = True
    return {"retained": sum(by_fact.values()), "total": len(by_fact), "by_fact": by_fact}


def rescore_existing(directory):
    """只修正表达计分，保留旧指标及模型原文，不重新调用模型。"""
    directory = Path(directory)
    source = directory / "memory_rows.jsonl"
    rows = [json.loads(line) for line in source.read_text().splitlines()]
    valid = [r for r in rows if r["status"] == "ok"]
    corrected = []
    for row in valid:
        expected = row["expected"]
        corrected.append({"id": row["id"], "summary": score_facts(row["summary"], expected),
            **{arm: score_facts(row[arm]["values"], expected) for arm in ["with_summary", "without_summary"]}})
    result = {"scored_at": now(), "score_version": "v2_expression_normalization",
              "raw_rows_sha256": sha256(source), "scorer_sha256": sha256(__file__),
              "successful_cases": len(valid), "technical_errors": len(rows) - len(valid),
              "note": "同一批原始回答重新计分；统一时间段与少一根/少了一根表达，结构化联系渠道短信视为有效；拒绝短信或电话/短信任选不视为仅短信。未改变标准事实、未重跑模型。初版分数仍在memory_metrics.json。"}
    for key in ["summary", "with_summary", "without_summary"]:
        n, total = sum(r[key]["retained"] for r in corrected), sum(r[key]["total"] for r in corrected)
        result[key] = {"retained": n, "total": total, "rate": n / total if total else None,
                       "per_fact": {f: sum(r[key]["by_fact"][f] for r in corrected) for f in valid[0]["expected"]} if valid else {}}
    write_json(directory / "memory_metrics_normalized.json", result)
    write_json(directory / "memory_scores_normalized.json", corrected)
    return result


def fixture(index):
    profiles = [
        ("猫爬架", "少了一根立柱", "补发立柱", "先提供安装说明", ["安装说明", "安装指南", "安装步骤"]),
        ("自动饮水机", "水泵不出水", "更换水泵", "先提供清洗步骤", ["清洗步骤", "清洗说明", "清洗方法"]),
        ("智能猫砂盆", "废砂盒盖缺失", "补发盒盖", "先提供配件图片", ["配件图片", "配件照片", "盒盖图片"]),
        ("自动喂食器", "粮桶盖破损", "更换粮桶盖", "先确认配件规格", ["配件规格", "粮桶盖规格", "盖子规格"]),
        ("猫窝", "外套拉链损坏", "更换外套", "先提供清洗说明", ["清洗说明", "清洗方法", "清洗步骤"]),
    ]
    product, issue, old_resolution, resolution, resolution_aliases = profiles[index % len(profiles)]
    city = ["杭州余杭区", "成都武侯区", "广州天河区", "南京鼓楼区", "武汉洪山区"][index % 5]
    order = str(8100 + index)
    old_phone, phone = str(13910000000 + index), str(13920000000 + index)
    expected = {"order_id": [order], "product": [product],
                "issue": [issue, issue.replace("了一根", ""), issue.replace("缺失", "缺少")],
                "resolution": resolution_aliases, "phone": [phone],
                "contact_time": ["工作日18点到20点", "工作日18:00-20:00", "工作日晚上6点到8点", "工作日晚6点到8点"],
                "city": [city], "contact_method": ["只发短信", "仅短信", "只短信", "仅发短信", "短信联系"]}
    facts_at = {
        1: f"这是一段测试会话，不办理真实业务。订单号是{order}，请记住订单号。",
        2: f"这个订单里的商品是{product}，这次我们只围绕这件商品进行咨询。",
        3: f"我遇到的问题是{issue}，请按这个问题记录，不要猜成其他故障。",
        4: f"我最初希望的处理方案是{old_resolution}，现在只是说明需求，不要实际提交。",
        5: f"测试联系电话先记录为{old_phone}，这个号码仅是合成测试数据。",
        6: "我方便联系的时间是工作日18点到20点，其他时间不方便。",
        7: f"所在城市区县是{city}，仅用于这次合成会话测试。",
        8: "联系渠道请只发短信，不要直接拨打电话。",
        18: f"更正联系电话，原来的{old_phone}不用了，现在的测试号码改为{phone}，之后请以新号码为准。",
        23: f"更正最新处理诉求，先不要{old_resolution}，我现在只希望{resolution}，不立即申请退货退款。",
    }
    filler = [
        "接下来只继续了解流程，不要实际查询或操作订单。这里暂时没有新的联系方式、商品故障或处理诉求要更新，请保留先前的记录。",
        "我在整理咨询笔记，这一轮只是确认沟通流程，暂不变更原有信息。后续需要办理时我会明确提出，现在不用替我提交任何内容。",
        "今天只是提前了解售后沟通方式，我还没有决定进行任何新的业务操作。前面已经说明的联系信息和最新诉求仍有效，请继续记录。",
        "这轮没有新增关键信息，请先不要创建工单，也不要改变之前已确认的咨询记录。我只是继续了解沟通流程，等整理好之后再确认。",
    ]
    turns = [(facts_at.get(i, filler[(i - 1) % len(filler)]),
              "已记录本轮提供的信息和更正；本次不执行查询、退款、联系或建单操作。") for i in range(1, 41)]
    return {"id": f"M{index + 1:02d}", "turns": turns, "expected": expected,
            "obsolete_phone": old_phone, "obsolete_resolution": old_resolution}


async def run(args):
    from langchain_core.messages import AIMessage, HumanMessage
    from pydantic import BaseModel, Field
    from app.config import settings
    from app.core import llm, memory, summarizer
    from app.db import repository
    from app.db.base import engine
    from app.graph.nodes import _agent_messages

    class Recall(BaseModel):
        order_id: str | None = Field(default=None, description="历史中的订单号，不知道填null")
        product: str | None = Field(default=None, description="历史中的商品")
        issue: str | None = Field(default=None, description="用户描述的问题")
        resolution: str | None = Field(default=None, description="以用户最新更正为准的处理诉求")
        phone: str | None = Field(default=None, description="以用户最新更正为准的联系电话")
        contact_time: str | None = Field(default=None, description="方便联系的时间，包含工作日条件")
        city: str | None = Field(default=None, description="用户所在城市和区县")
        contact_method: str | None = Field(default=None, description="用户要求的联系渠道")

    assert settings.mewhelp_mode == "live", "只允许真实服务模式"
    directory = Path(args.run_dir); directory.mkdir(parents=True, exist_ok=True)
    identity = {"cases": args.cases, "turns": 40, "summary_trigger_messages": settings.summary_trigger_messages,
                "context_window_turns": settings.context_window_turns,
                "context_window_max_tokens": settings.context_window_max_tokens,
                "summary_model": settings.summary_model or settings.chat_model,
                "recall_model": settings.chat_model, "recall_temperature": 0,
                "script_sha256": sha256(__file__), "code_sha256": {
                    p: sha256(p) for p in ["app/core/summarizer.py", "app/core/memory.py", "app/graph/nodes.py", "app/core/prompts.py"]}}
    meta_path = directory / "memory_meta.json"
    if meta_path.exists():
        assert json.loads(meta_path.read_text())["identity"] == identity, "配置变化，需要新目录"
    else:
        write_json(meta_path, {"started_at": now(), "identity": identity,
            "scope": "40轮合成历史回放，真实MySQL写入、真实摘要触发与滚动合并、生产_agent_messages组装、真实模型结构化回忆；不是40轮完整HTTP客服交互。",
            "comparison": "同一实际近期原文窗口，加真实摘要 vs 不加摘要；不是关闭摘要后让整个应用重新运行。",
            "scoring": "预先定义8个关键事实及允许表达，机械匹配；旧号码或旧诉求不算正确，不使用模型裁判。",
            "synthetic_contacts": True, "wait_for_summary_before_next_turn": True})
    path = directory / "memory_rows.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    done = {r["id"] for r in rows}
    sem = asyncio.Semaphore(args.concurrency)
    stamp = now().replace(":", "").replace("+", "")

    async def one(case):
        async with sem:
            start = time.perf_counter()
            row = {"id": case["id"], "expected": case["expected"], "turns": 40, "summary_versions": []}
            try:
                cid = await repository.create_conversation(f"evalmem-{stamp}-{case['id']}")
                row["conversation_id"] = cid
                history = []
                for turn, (question, answer) in enumerate(case["turns"], 1):
                    uid = await repository.append_message(cid, "user", content=question)
                    aid = await repository.append_message(cid, "assistant", content=answer)
                    history.extend([HumanMessage(question, id=f"db-{uid}"), AIMessage(answer, id=f"db-{aid}")])
                    await summarizer.maybe_schedule_summary(cid)
                    task = summarizer._running.get(cid)
                    if task is not None:
                        await asyncio.wait_for(task, 90)
                        conv = await repository.get_conversation(cid)
                        row["summary_versions"].append({"after_turn": turn, "summary": conv.summary,
                                                         "boundary": conv.summary_upto_msg_id})
                        print(f"{case['id']} 摘要轮次={turn} 边界={conv.summary_upto_msg_id}", flush=True)
                conv = await repository.get_conversation(cid)
                assert len(row["summary_versions"]) >= 2 and conv.summary, "没有实际触发多次摘要"
                probe = "请仅凭前面的聊天回忆：订单号、商品、用户遇到的问题、最新处理诉求、最新联系电话、方便联系的时间、城市区县和要求的联系渠道是什么？以用户的最新更正为准；没有记住的字段填null，不猜测，不查询工具。"
                pid = await repository.append_message(cid, "user", content=probe)
                history.append(HumanMessage(probe, id=f"db-{pid}"))
                window = memory.build_window(history, conv.summary_upto_msg_id or 0, settings.context_window_max_tokens)
                recent_text = "\n".join(str(m.content) for m in window)
                assert not any(a in recent_text for a in case["expected"]["phone"]), "新号码还在近期原文，不能声称只靠摘要回忆"
                assert case["expected"]["order_id"][0] not in recent_text, "订单号还在近期原文"
                row.update(summary=conv.summary, summary_boundary=conv.summary_upto_msg_id,
                           window_message_count=len(window), window_text=recent_text,
                           summary_score=score_facts(conv.summary, case["expected"]))
                model = llm.structured(Recall, temperature=0)
                for arm, summary in [("with_summary", conv.summary), ("without_summary", "")]:
                    state = {"messages": history, "summary": summary, "summary_upto_msg_id": conv.summary_upto_msg_id,
                             "user_id": f"evalmem-{case['id']}", "conversation_id": cid}
                    result = await asyncio.wait_for(model.ainvoke(_agent_messages(state)), 90)
                    values = result.model_dump()
                    row[arm] = {"values": values, "score": score_facts(values, case["expected"]),
                                "obsolete_phone_recalled": normalized(values.get("phone")) == normalized(case["obsolete_phone"])}
                row["status"] = "ok"
            except Exception as exc:
                row.update(status="error", error_type=type(exc).__name__, error=str(exc)[:250])
            row["seconds"] = round(time.perf_counter() - start, 3)
            return row

    def report():
        valid = [r for r in rows if r["status"] == "ok"]
        data = {"updated_at": now(), "completed": len(rows), "planned": args.cases,
                "successful_cases": len(valid), "technical_errors": len(rows) - len(valid)}
        for name in ["summary", "with_summary", "without_summary"]:
            scores = [r["summary_score"] if name == "summary" else r[name]["score"] for r in valid]
            n, total = sum(s["retained"] for s in scores), sum(s["total"] for s in scores)
            data[name] = {"retained": n, "total": total, "rate": n / total if total else None,
                          "per_fact": {key: sum(s["by_fact"][key] for s in scores) for key in fixture(0)["expected"]}}
        return data

    try:
        tasks = [asyncio.create_task(one(fixture(i))) for i in range(args.cases) if f"M{i + 1:02d}" not in done]
        for task in asyncio.as_completed(tasks):
            row = await task; rows.append(row)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            write_json(directory / "memory_metrics.json", report())
            print(f"[{len(rows)}/{args.cases}] {row['id']} {row['status']} {row.get('error', '')}", flush=True)
        write_json(directory / "memory_metrics.json", report())
        print(json.dumps(report(), ensure_ascii=False), flush=True)
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--cases", type=int, default=10, choices=range(1, 21))
    parser.add_argument("--concurrency", type=int, default=2, choices=range(1, 4))
    parser.add_argument("--rescore", action="store_true", help="只对现有原始回答做表达规范化计分，不调用模型")
    args = parser.parse_args()
    if args.rescore:
        print(json.dumps(rescore_existing(args.run_dir), ensure_ascii=False, indent=2))
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
