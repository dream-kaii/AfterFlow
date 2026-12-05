from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.core import coref


@pytest.mark.parametrize("history", ["", "  \n\t", None])
async def test_no_history_returns_original_without_creating_model(monkeypatch, history):
    factory = Mock(side_effect=RuntimeError("没有历史时不应创建模型"))
    monkeypatch.setattr(coref, "get_chat_model", factory)
    query = "订单1001的物流到哪了？"
    assert await coref.resolve(query, history) == query
    factory.assert_not_called()


@pytest.mark.parametrize("history", ["用户:我问的是订单1001。", "(早前对话摘要:用户正在咨询订单1001。)"])
async def test_history_or_summary_still_uses_model(monkeypatch, history):
    received = []

    async def reply(prompt):
        received.append(prompt.to_messages())
        return AIMessage("订单1001的物流到哪了？")

    factory = Mock(return_value=RunnableLambda(reply))
    monkeypatch.setattr(coref, "get_chat_model", factory)
    assert await coref.resolve("那它到哪了？", history) == "订单1001的物流到哪了？"
    factory.assert_called_once()
    assert history in received[0][-1].content


async def test_model_failure_with_history_keeps_original_fallback(monkeypatch):
    factory = Mock(side_effect=RuntimeError("上游不可用"))
    monkeypatch.setattr(coref, "get_chat_model", factory)
    assert await coref.resolve("它到哪了？", "用户:订单1001") == "它到哪了？"
    factory.assert_called_once()
