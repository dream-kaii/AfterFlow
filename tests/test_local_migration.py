"""迁移本地适配器的协议/检索回归；不代表真实模型或 Milvus 验收。"""
import math

import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from app.config import PROJECT_ROOT, Settings, settings
from app.core import coref, flywheel, intent, llm, query_understanding, selfcheck
from app.core.prompts import RAG_ANSWER_PROMPT
from app.local.model import BANNER, LocalChatModel
from app.local.search import DIM, LocalIndex, hash_embedding, relevance


@pytest.fixture(autouse=True)
def local_mode(monkeypatch):
    monkeypatch.setattr(settings, "mewhelp_mode", "local")


@pytest.mark.parametrize("query,label", [
    ("订单 1001 的物流到哪了", "物流"), ("查订单1001", "订单"),
    ("退货运费由谁承担", "商品咨询"), ("我想退款", "退款退货"),
    ("猫砂盆漏电了，帮我建个工单跟进", "人工"), ("投诉服务", "投诉"),
    ("保修期多久", "售后"), ("你好", "闲聊"), ("嗯", "其他"),
])
async def test_structured_intent(query, label):
    assert (await intent.classify(query))["intent"] == label


async def test_structured_tasks():
    result = await query_understanding.understand("猫砂盆 Pro 参数")
    assert result["standard"] == "猫砂盆 Pro 参数"
    assert len(await query_understanding.expand_queries("我想退款")) == 3
    assert (await selfcheck.check_sufficient("运费", ["运费由买家承担"]))["useful"]
    assert not (await selfcheck.check_sufficient("星际独角兽", ["满99包邮"]))["useful"]
    result = await flywheel.normalize_and_match("测试缺口", [{"id": 7, "normalized_question": "测试缺口"}])
    assert result.matched_question_id == 7


async def test_reference_resolution():
    assert "1001" in await coref.resolve("那它物流到哪了", "用户:订单 1001 的状态")
    assert await coref.resolve("运费怎么算", "用户:订单 1001") == "运费怎么算"
    assert await coref.resolve("它的物流到哪了", '用户:订单1001\n客服:{"order_id":"1001","amount":1739,"tracking_no":"SF213502378238"}') == "订单 1001：它的物流到哪了"


@pytest.mark.parametrize("question,name", [("订单1001保修期", "query_warranty"),
    ("订单1001退货进度", "query_return_status"), ("查询商品猫粮的库存", "query_product")])
def test_local_business_tools(question, name):
    model = LocalChatModel()
    tools = [{"type": "function", "function": {"name": n, "description": n,
              "parameters": {"type": "object", "properties": {}}}} for n in [name, "submit_refund"]]
    reply = model.bind_tools(tools).invoke([HumanMessage(question),
        HumanMessage('已检索到的知识证据\n退款判定任务\n{"order_id":"1001"}')])
    assert reply.tool_calls[0]["name"] == name


def test_unsupported_task_is_not_faked():
    from pydantic import BaseModel
    class UnknownTask(BaseModel):
        normalized_question: str
        unknown_required_field: str
    with pytest.raises(Exception):
        llm.structured(UnknownTask).invoke([HumanMessage("用户原话:测试")])


async def test_text_and_tool_stream():
    model = LocalChatModel()
    messages = RAG_ANSWER_PROMPT.invoke({"query": "积分入账", "evidence": "[1] 积分: 规则\n订单完成后7天入账。"})
    chunks = [m async for m in model.astream(messages)]
    text = "".join(m.content for m in chunks)
    assert BANNER in text and "订单完成后7天入账。" in text and "[1]" in text
    tools = [{"type": "function", "function": {"name": "query_order", "description": "查订单",
              "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}}}}]
    bound = model.bind_tools(tools)
    chunks = [m async for m in bound.astream([HumanMessage("订单1001")])]
    merged = chunks[0]
    for chunk in chunks[1:]:
        merged += chunk
    assert merged.tool_calls[0]["args"] == {"order_id": "1001"}


def test_logistics_follows_order_result():
    model = LocalChatModel()
    tools = [{"type": "function", "function": {"name": n, "description": n,
              "parameters": {"type": "object", "properties": {}}}} for n in ["query_order", "query_logistics"]]
    result = model.bind_tools(tools).invoke([
        HumanMessage("订单1001物流到哪了"),
        ToolMessage('{"tracking_no":"SF123"}', tool_call_id="call_1", name="query_order"),
    ])
    assert result.tool_calls[0]["name"] == "query_logistics"
    assert result.tool_calls[0]["args"] == {"tracking_no": "SF123"}


def test_embeddings_deterministic():
    vector = hash_embedding("猫砂盆 Pro 运费")
    assert vector == hash_embedding("猫砂盆 Pro 运费") and len(vector) == DIM
    assert math.isclose(sum(v*v for v in vector), 1)
    assert relevance("运费", "运费由买家承担") == 1
    assert hash_embedding("") == [0.] * DIM


def test_local_index_persistence_and_hybrid(tmp_path):
    path = tmp_path / "index.sqlite"
    index = LocalIndex(str(path))
    rows = [{"id": i, "text": text, "dense": hash_embedding(text), "question": text,
             "answer": text, "category": category, "section_path": text, "content_type": "faq"}
            for i, text, category in [(1, "运费 满99包邮", "运费"), (2, "猫砂盆 Pro 自动清理", "商品")]]
    index.upsert("test", rows)
    index.upsert("test", rows)
    assert LocalIndex(str(path)).query("test", "id >= 0", ["count(*)"])[0]["count(*)"] == 2
    assert index.hybrid("test", hash_embedding("猫砂盆 Pro"), "猫砂盆 Pro", 2, 5)[0]["id"] == 2
    assert [r["id"] for r in index.ranked("test", "运费", "sparse", 5, "运费")] == [1]
    index.drop_collection("test")
    assert not index.has_collection("test")


def test_settings_paths(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    config = Settings(_env_file=None, chat_model="placeholder", chat_base_url="https://example.invalid/v1",
                      chat_api_key="your_key", embed_api_key="your_key", rerank_api_key="your_key",
                      database_url="sqlite+aiosqlite:///data/demo.sqlite", checkpointer_db_path="data/test.sqlite")
    assert str(PROJECT_ROOT / "data/demo.sqlite") in config.database_url
    assert config.checkpointer_db_path == str(PROJECT_ROOT / "data/test.sqlite")


async def test_initialize_is_idempotent(db_session_factory, monkeypatch):
    from scripts import init_db
    from sqlalchemy import text
    async with db_session_factory() as session:
        monkeypatch.setattr(init_db, "engine", session.bind)
        await init_db.initialize()
        await init_db.initialize()
        assert (await session.execute(text("SELECT COUNT(*) FROM faq"))).scalar_one() == 6
        assert (await session.execute(text("SELECT COUNT(*) FROM conversations"))).scalar_one() == 2


def test_live_placeholders_block_start(monkeypatch):
    from scripts.manage import configured_live
    monkeypatch.setattr(settings, "chat_api_key", "your_api_key_here")
    with pytest.raises(RuntimeError, match="CHAT_API_KEY"):
        configured_live()


def test_owned_process_requires_project(monkeypatch):
    from scripts import manage
    from types import SimpleNamespace
    monkeypatch.setattr(manage.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="uvicorn app.main:app"))
    assert not manage.owned_process(123)
    monkeypatch.setattr(manage.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=f"python -m scripts.manage --project-root {PROJECT_ROOT}"))
    assert manage.owned_process(123)


def test_no_ready_on_ports_only(monkeypatch):
    from scripts import manage
    monkeypatch.setattr(manage, "available", lambda port: False)
    class Offline:
        def open(self, *a, **k):
            raise OSError("not ready")
    monkeypatch.setattr(manage.urllib.request, "build_opener", lambda *a: Offline())
    assert not manage.services_ready("all")


async def test_health_and_readiness(db_session_factory, monkeypatch, tmp_path):
    from app.api import health
    index = LocalIndex(str(tmp_path / "health.sqlite"))
    index.upsert("knowledge", [{"id": 1}])
    monkeypatch.setattr(health.milvus_client, "get_client", lambda: index)
    monkeypatch.setattr(health.runtime, "get_graph", lambda: object())
    from types import SimpleNamespace
    async def specs():
        return [SimpleNamespace(name=n) for n in ["query_logistics", "query_warranty", "query_return_status"]]
    monkeypatch.setattr(health.registry, "get_all_specs", specs)
    assert (await health.healthz()).status_code == 200
    assert (await health.readyz()).status_code == 200


async def test_reset_requires_confirmation():
    from scripts.reset_kb import reset
    with pytest.raises(RuntimeError, match="CONFIRM=YES"):
        await reset()


class _FakeMySQL:
    def __init__(self, tables=(), done=()):
        self.tables = set(tables)
        self.done = set(done)
        self.executed = []

    async def exec_driver_sql(self, statement):
        from types import SimpleNamespace
        if "information_schema.tables" in statement:
            return SimpleNamespace(scalars=lambda: self.tables)
        if statement == "SELECT name FROM schema_migrations":
            return SimpleNamespace(scalars=lambda: self.done)
        self.executed.append(statement)
        if statement.startswith("CREATE TABLE IF NOT EXISTS schema_migrations"):
            self.tables.add("schema_migrations")

    async def execute(self, statement, params):
        self.done.add(params["name"])


async def test_mysql_migration_new_and_repeat():
    from scripts.init_db import migrate_mysql
    conn = _FakeMySQL()
    await migrate_mysql(conn)
    assert len(conn.done) == 9
    count = len(conn.executed)
    await migrate_mysql(conn)
    assert len(conn.executed) == count + 1
    assert all("seed" not in name for name in conn.done)


async def test_mysql_existing_untracked_is_rejected():
    from scripts.init_db import migrate_mysql
    conn = _FakeMySQL(tables=["conversations"])
    with pytest.raises(RuntimeError, match="拒绝重复 ALTER"):
        await migrate_mysql(conn)
    assert conn.executed == []


async def test_mysql_partial_records_skip_applied_files():
    from scripts.init_db import migrate_mysql
    conn = _FakeMySQL(tables=["conversations", "schema_migrations"], done=["ch02-ddl.sql"])
    await migrate_mysql(conn)
    assert not any("CREATE TABLE conversations" in statement for statement in conn.executed)
    assert len(conn.done) == 9


def test_dynamic_product_route_uses_tools_in_both_modes(monkeypatch):
    from app.graph.routing import route_by_intent
    state = {"intent": "商品咨询", "resolved_query": "查询商品猫粮的库存"}
    assert route_by_intent(state) == "business"
    monkeypatch.setattr(settings, "mewhelp_mode", "live")
    assert route_by_intent(state) == "business"


def test_sql_split_quoted_semicolon():
    from scripts.init_db import statements
    assert list(statements("-- 注释;\nINSERT INTO t VALUES ('a;b'); SELECT 1;")) == ["INSERT INTO t VALUES ('a;b')", "SELECT 1"]
