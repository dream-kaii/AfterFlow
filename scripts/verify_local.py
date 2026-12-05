"""通过真实 HTTP/SSE 驱动 local 应用；保留明确标记的验收会话与数据。"""
import argparse
import datetime as dt
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

import httpx
from sqlalchemy.engine import make_url

from app.config import PROJECT_ROOT, settings


PAGES = ("/", "/admin", "/kb", "/rag-eval", "/review", "/observability", "/topics",
         "/topics/questions", "/acceptance", "/acceptance/eval", "/acceptance/data", "/acceptance/errors")
READ_APIS = ("/api/admin/overview", "/api/kb/overview", "/api/kb/staging", "/api/review/queue",
             "/api/observability/overview", "/api/topics/distribution", "/api/rag-eval/overview",
             "/api/acceptance/overview", "/api/acceptance/data", "/api/acceptance/eval",
             "/api/acceptance/errors", "/api/jobs")


def sse(response):
    response.raise_for_status()
    assert "text/event-stream" in response.headers["content-type"]
    assert "event: error" not in response.text, response.text
    assert "data: [DONE]" in response.text, response.text
    return [json.loads(line[6:]) for line in response.text.splitlines()
            if line.startswith("data: ") and line != "data: [DONE]"]


def read_db(statement, params=()):
    path = make_url(settings.database_url).database
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(statement, params)]


def ticket_count(cid):
    return read_db("SELECT COUNT(*) AS n FROM tickets WHERE conversation_id=?", (cid,))[0]["n"]


def text_of(events):
    return "".join(ev.get("delta", "") for ev in events)


def verify(client, report):
    def record(name, value):
        report["checks"][name] = value
        print("通过：", name, flush=True)

    def agent(message):
        response = client.post("/api/agent", json={"user_id": report["user_id"], "message": message})
        response.raise_for_status()
        return response.json()

    ready = client.get("/readyz")
    ready.raise_for_status()
    assert ready.json()["mode"] == "local" and all(ready.json()["checks"].values())
    record("readiness", ready.json())
    health = client.get("/healthz")
    health.raise_for_status()
    assert health.json()["real_model"] is False
    routes = {}
    for path in PAGES + READ_APIS + ("/openapi.json", "/static/acceptance.js", "/static/acceptance.css"):
        response = client.get(path)
        response.raise_for_status()
        routes[path] = response.status_code
    record("pages_and_read_apis", routes)
    acceptance = client.get("/api/acceptance/overview").json()
    assert all(block["status"] == "missing" for block in acceptance["blocks"]), acceptance
    record("classifier_missing_not_faked", True)

    logistics = agent("订单 1001 的物流到哪了")
    assert [tc["name"] for tc in logistics["tool_calls"]] == ["query_order", "query_logistics"]
    order, tracking = [json.loads(result["content"]) for result in logistics["tool_results"]]
    assert tracking["tracking_no"] == order["tracking_no"]
    assert all(result["ok"] for result in logistics["tool_results"])
    record("logistics_order_then_real_mcp", logistics)
    for question, tool in [("订单1001保修期到什么时候", "query_warranty"),
                           ("订单1001的退货进度", "query_return_status"),
                           ("查询商品猫粮的库存", "query_product")]:
        result = agent(question)
        assert tool in [tc["name"] for tc in result["tool_calls"]], result
        assert "submit_refund" not in [tc["name"] for tc in result["tool_calls"]], result
        assert all(tr["ok"] for tr in result["tool_results"]), result
        record(tool + "_actual_call", result)

    events = sse(client.post("/api/chat", json={"user_id": report["user_id"], "message": "订单1001的物流到哪了"}))
    assert [ev["name"] for ev in events if ev.get("event") == "tool"] == ["query_order", "query_logistics"]
    assert "本地演示" in text_of(events) and any(ev.get("event") == "done" for ev in events)
    record("logistics_sse", events)

    events = sse(client.post("/api/chat", json={"user_id": report["user_id"], "message": "退货运费由谁承担"}))
    citations = next(ev["items"] for ev in events if ev.get("event") == "citations")
    assert citations and "买家承担" in text_of(events) and "平台承担" in text_of(events)
    assert "[" in text_of(events)
    record("rag_sse_citations", events)

    for strategy in ("vector", "bm25", "hybrid", "hybrid_rerank"):
        response = client.post("/api/kb/search", json={"q": "猫砂盆 Pro", "strategy": strategy})
        response.raise_for_status()
        assert response.json()["hits"]
    record("four_retrieval_strategies", True)

    refund = agent("我想退款")
    assert refund["interrupt"]["type"] == "select_order"
    events = sse(client.post("/api/actions/resume", json={"conversation_id": refund["conversation_id"], "order_id": "1001"}))
    forms = [item for ev in events if ev.get("event") == "actions" for item in ev["items"] if item["type"] == "refund_form"]
    assert forms[0]["draft"]["order_id"] == "1001" and ticket_count(refund["conversation_id"]) == 0
    response = client.post("/api/actions/create-refund", json={"conversation_id": refund["conversation_id"], "order_id": "1001", "reason": "不想要了"})
    response.raise_for_status()
    assert ticket_count(refund["conversation_id"]) == 1
    record("refund_resume_and_ticket_only", {"interrupt": refund, "events": events, "form": response.json()})

    for confirmed in (False, True):
        ticket = agent("猫砂盆漏电了，帮我建个工单跟进")
        cid = ticket["conversation_id"]
        assert ticket["interrupt"]["type"] == "confirm_ticket" and ticket_count(cid) == 0
        events = sse(client.post("/api/actions/resume", json={"conversation_id": cid, "confirmed": confirmed}))
        assert ticket_count(cid) == int(confirmed)
        record("ticket_confirm" if confirmed else "ticket_cancel", {"conversation_id": cid, "events": events})

    suffix = report["run_id"].replace("-", "")
    question = f"migration_verification_{suffix}"
    answer = agent(question)
    assert "暂时没有查到" in answer["answer"]
    rows = read_db("SELECT * FROM low_confidence_questions WHERE conversation_id=?", (answer["conversation_id"],))
    assert rows and rows[0]["raw_question"] == question
    batch = subprocess.run([sys.executable, "-m", "scripts.flywheel_pipeline"], cwd=PROJECT_ROOT, capture_output=True, text=True)
    assert batch.returncode == 0, batch.stderr
    rows = read_db("SELECT * FROM low_confidence_questions WHERE conversation_id=?", (answer["conversation_id"],))
    review_id = rows[0]["matched_review_id"]
    assert review_id
    detail = client.get(f"/api/review/{review_id}")
    detail.raise_for_status()
    assert detail.json()["normalized_question"] == question
    reviewed_answer = "【验收数据，非业务政策】该协议仅用于验证人工审核写回与检索流程，不提供真实业务服务。"
    response = client.post(f"/api/review/{review_id}/approve", json={"approved_answer": reviewed_answer})
    response.raise_for_status()
    search = client.post("/api/kb/search", json={"q": question, "strategy": "hybrid_rerank"})
    search.raise_for_status()
    assert any(hit["answer"] == reviewed_answer for hit in search.json()["hits"])
    record("low_confidence_flywheel_review_writeback", {"question": question, "review_id": review_id, "batch_stdout": batch.stdout, "approval": response.json()})

    preview = client.post("/api/kb/preview", json={"file": "returns-policy.md"})
    preview.raise_for_status()
    assert preview.json()["total"] > 0
    record("knowledge_preview", {"total": preview.json()["total"]})
    messages = client.get(f"/api/conversations/{logistics['conversation_id']}/messages")
    messages.raise_for_status()
    record("saved_messages", messages.json())
    suspended = agent("迁移验收：设备无法启动，请帮我建个工单跟进")
    assert suspended["interrupt"]["type"] == "confirm_ticket"
    report["restart_conversation_id"] = suspended["conversation_id"]
    report["logistics_conversation_id"] = logistics["conversation_id"]
    report["knowledge_count"] = client.get("/api/kb/overview").json()["chunks"]["total"]
    record("suspended_for_restart", suspended)


def verify_after_restart(client, report):
    cid = report["restart_conversation_id"]
    assert ticket_count(cid) == 0
    before = client.get("/api/kb/overview").json()["chunks"]["total"]
    assert before == report["knowledge_count"]
    events = sse(client.post("/api/actions/resume", json={"conversation_id": cid, "confirmed": True}))
    assert ticket_count(cid) == 1
    response = client.post("/api/agent", json={"user_id": report["user_id"], "conversation_id": report["logistics_conversation_id"], "message": "它的物流到哪了"})
    response.raise_for_status()
    assert "query_logistics" in [tc["name"] for tc in response.json()["tool_calls"]]
    calls = [tc for tc in response.json()["tool_calls"] if tc["name"] == "query_order"]
    assert calls[-1]["args"]["order_id"] == "1001", response.json()
    results = [tr for tr in response.json()["tool_results"] if tr["name"] == "query_logistics"]
    assert results[-1]["ok"], response.json()
    report["checks"]["restart_persistence_and_interrupt_resume"] = {"events": events, "knowledge_count": before, "conversation": response.json()}
    print("通过：重启数据与检查点持久化", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=f"http://127.0.0.1:{settings.app_port}")
    parser.add_argument("--resume-report", type=Path)
    args = parser.parse_args()
    if settings.mewhelp_mode != "local":
        raise RuntimeError("此验收仅允许 local 模式，不会发送真实模型请求")
    if not args.base_url.startswith("http://127.0.0.1:"):
        raise RuntimeError("仅允许本机 HTTP 地址")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    report = json.loads(args.resume_report.read_text()) if args.resume_report else {
        "run_id": stamp + "-" + uuid.uuid4().hex[:8], "user_id": "migration-verification-" + stamp,
        "mode": "local", "real_model_verified": False, "checks": {},
    }
    path = PROJECT_ROOT / "log/verification" / ("http-local-restart-" + stamp + ".json" if args.resume_report else "http-local-" + report["run_id"] + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.Client(base_url=args.base_url, timeout=60, trust_env=False) as client:
            if args.resume_report:
                verify_after_restart(client, report)
            else:
                verify(client, report)
        report["ok"] = True
    except BaseException as exc:
        report["ok"] = False
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("验收记录：", path, flush=True)


if __name__ == "__main__":
    main()
