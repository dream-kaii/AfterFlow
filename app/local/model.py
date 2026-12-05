"""确定性模型替身：验证图、协议与工具链，不验证模型智能或业务决策准确率。"""
import json
import re
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

from app.local.search import relevance


BANNER = "【本地演示，无真实模型】"


def _query(text):
    match = re.search(r"(?:当前用户这句话|用户这句话|用户问法|用户问题|用户原话):([^\n]*)", text)
    return match[1].strip() if match else text.strip()


def _intent(query):
    if re.search(r"建.{0,3}工单|转人工|人工.{0,4}跟进", query):
        return "人工"
    if "投诉" in query:
        return "投诉"
    if re.search(r"退货政策|退换货规则|退款流程|运费|包邮|发票|会员|积分|支持.{0,4}分期", query):
        return "商品咨询"
    if re.search(r"退货|退款|想退|能退|换货", query):
        return "退款退货"
    if re.search(r"保修|维修|售后|坏了", query):
        return "售后"
    if re.search(r"物流|快递|到哪|发货|签收", query):
        return "物流"
    if "订单" in query:
        return "订单"
    if re.search(r"你好|谢谢|您好|再见", query):
        return "闲聊"
    return "商品咨询" if len(query) >= 5 else "其他"


def _structured(parameters, text):
    properties = parameters.get("properties", {})
    query = _query(text)
    if "intent" in properties:
        return {"intent": _intent(query), "confidence": .8}
    if "standard" in properties:
        return {"standard": query, "expanded": []}
    if "queries" in properties:
        return {"queries": [query, query + " 退换货政策", query + " 售后申请流程"]}
    if "useful" in properties:
        evidence = text.split("检索证据:\n", 1)[-1]
        useful = evidence != text and relevance(query, evidence) >= .3
        return {"useful": useful, "reason": "本地字词覆盖检查；不代表真实模型的证据充分性判断"}
    if "request_type" in properties:
        request_type = next((label for pattern, label in [("退款|退货|退钱", "退款"), ("换货", "换货"),
                            ("维修|修理", "维修"), ("投诉", "投诉")] if re.search(pattern, query)), "其他")
        order = re.search(r"(?<!\d)(\d{4,})(?!\d)", query)
        return {"request_type": request_type, "order_id": order[1] if order else None,
                "expected_solution": query}
    if "normalized_question" in properties:
        match = None
        for identifier, candidate in re.findall(r"- id=(\d+): ([^\n]+)", text):
            if candidate.strip() == query:
                match = int(identifier)
                break
        return {"normalized_question": query, "matched_question_id": match,
                "ai_suggested_answer": "本地演示不生成政策答案，请人工补充并审核。"}
    raise NotImplementedError("本地替身不支持此结构化任务；请配置真实模型后运行")


def _call(name, arguments):
    return AIMessage(content="", tool_calls=[{"name": name, "args": arguments,
                     "id": "call_" + uuid.uuid4().hex, "type": "tool_call"}])


class LocalChatModel(BaseChatModel):
    model_name: str = "local-deterministic-demo"

    @property
    def _llm_type(self):
        return "local-deterministic-demo"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools],
                         tool_choice=tool_choice, **kwargs)

    def _reply(self, messages, tools):
        system = "\n".join(str(m.content) for m in messages if isinstance(m, SystemMessage))
        human = [m for m in messages if isinstance(m, HumanMessage)]
        text = str(human[-1].content) if human else ""
        if len(tools) == 1:
            function = tools[0]["function"]
            fields = function.get("parameters", {}).get("properties", {})
            if set(fields).intersection({"intent", "standard", "queries", "useful", "request_type", "normalized_question"}):
                return _call(function["name"], _structured(function["parameters"], text))
        if "问题补全器" in system:
            query = _query(text)
            if re.search(r"它|这一单|这个订单", query) and not re.search(r"\d{4,}", query):
                history = text.split("用户这句话:", 1)[0]
                orders = re.findall(r'(?:订单(?:号)?[\s:：]*|"order_id"\s*:\s*")(\d{4,})', history)
                if orders:
                    query = f"订单 {orders[-1]}：{query}"
            return AIMessage(content=query)
        if "摘要" in system and "summary" not in system.lower():
            return AIMessage(content=text[-400:])
        context = "\n".join(str(m.content) for m in human if "已检索到的知识证据" in str(m.content))
        real_human = [m for m in human if "已检索到的知识证据" not in str(m.content)]
        query = _query(str(real_human[-1].content)) if real_human else _query(text)
        last_user = next((i for i in range(len(messages) - 1, -1, -1)
                          if isinstance(messages[i], HumanMessage) and messages[i] in real_human), -1)
        results = [m for m in messages[last_user + 1:] if isinstance(m, ToolMessage)]
        available = {tool["function"]["name"] for tool in tools}
        completed = {m.name for m in results}
        order = re.search(r"(?<!\d)(\d{4,})(?!\d)", query)
        oid = order[1] if order else None
        if re.search(r"保修|在保|退货进度|退款进度|退货.{0,4}(?:哪一步|状态)", query):
            name = "query_warranty" if re.search(r"保修|在保", query) else "query_return_status"
            if not oid:
                matches = re.findall(r'"order_id"\s*:\s*"(\d+)"', context)
                oid = matches[-1] if matches else None
            if oid and name in available and name not in completed:
                return _call(name, {"order_id": oid})
            if results:
                return AIMessage(content=BANNER + "售后查询结果（原项目模拟数据）：\n" +
                                 "\n".join(f"{m.name}：{m.content}" for m in results))
        if re.search(r"库存|有货|多少钱|价格", query) and "query_product" in available:
            if "query_product" not in completed:
                product = re.sub(r"^(?:查询|查一下)?商品\s*", "", query)
                product = re.split(r"(?:的)?(?:库存|有货|多少钱|价格)", product)[0].strip()
                return _call("query_product", {"product_name": product or query})
        if "退款判定任务" in context:
            if "submit_refund" not in completed and "submit_refund" in available:
                matches = re.findall(r'"order_id"\s*:\s*"(\d+)"', context)
                if matches:
                    return _call("submit_refund", {"order_id": matches[-1]})
            return AIMessage(content=BANNER + "已展示退款工单申请选项。是否符合退货条件及是否退款成功，须由真实售后服务审核。")
        if re.search(r"建.{0,3}工单|人工.{0,4}跟进", query):
            if "create_ticket" not in completed and "create_ticket" in available:
                description = re.sub(r"[，,。]?帮我建.{0,3}工单.*$", "", query).strip()
                if len(description) < 5:
                    return AIMessage(content=BANNER + "请先说明需要跟进的问题，我会展示工单预览供您确认。")
                return _call("create_ticket", {"description": description, "ticket_type": "售后"})
        if re.search(r"物流|快递|到哪|发货|订单", query) and not context:
            if not oid:
                return AIMessage(content=BANNER + "请提供要查询的订单号。")
            if "query_order" not in completed and "query_order" in available:
                return _call("query_order", {"order_id": oid})
            if "query_logistics" not in completed and "query_logistics" in available and re.search(r"物流|快递|到哪", query):
                order_result = next((m for m in results if m.name == "query_order"), None)
                try:
                    tracking = json.loads(order_result.content).get("tracking_no")
                except (ValueError, AttributeError, TypeError):
                    tracking = None
                if tracking:
                    return _call("query_logistics", {"tracking_no": tracking})
        if results:
            parts = [f"{m.name}：{m.content}" for m in results]
            return AIMessage(content=BANNER + "查询结果如下（业务查询为原项目模拟数据）：\n" + "\n".join(parts))
        evidence = context or (text if "知识证据:" in text else "")
        citations = re.findall(r"(?:^|\n)\[(\d+)\] (.*?)(?=\n\[\d+\] |\n\n## |\Z)",
                               evidence, flags=re.S)
        if citations:
            ranked = sorted(citations, key=lambda c: relevance(query, c[1]), reverse=True)
            return AIMessage(content=BANNER + "\n" + "\n".join(f"{body}[{number}]" for number, body in ranked[:2]))
        if "query_faq" in available:
            return _call("query_faq", {"keyword": query})
        return AIMessage(content=BANNER + "本地替身仅支持流程演示；请配置真实模型以处理自由对话。")

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self._reply(messages, kwargs.get("tools", []))
        reply.usage_metadata = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self._reply(messages, kwargs.get("tools", []))
        if reply.tool_calls:
            calls = [{"name": tc["name"], "args": json.dumps(tc["args"], ensure_ascii=False),
                      "id": tc["id"], "index": i} for i, tc in enumerate(reply.tool_calls)]
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=calls))
        else:
            for offset in range(0, len(reply.content), 16):
                yield ChatGenerationChunk(message=AIMessageChunk(content=reply.content[offset:offset + 16]))
