"""使用合成文本验证当前中转的全新无远程状态请求链，不保存任何密钥。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid


REMOTE_STATE_TYPES = {"thinking", "redacted_thinking", "reasoning", "item_reference"}


def replayable(content):
    return [b for b in content if b.get("type") in {"text", "tool_use"}]


def text_of(response):
    return "".join(b.get("text", "") for b in response.get("content", [])
                   if b.get("type") == "text")


def run(base_url, model):
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")
    if not token:
        raise RuntimeError("当前进程未提供中转凭据；不读取其他项目的密钥")
    endpoint = base_url.rstrip("/") + "/v1/messages"
    key_fingerprint = hashlib.sha256(token.encode()).hexdigest()[:12]
    results = []
    headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01",
               "Authorization": "Bearer " + token, "x-api-key": token}

    def request(label, messages, chain_id, **extra):
        payload = {"model": model, "max_tokens": 256, "stream": False,
                   "metadata": {"user_id": chain_id}, "messages": messages, **extra}
        forbidden = {"previous_response_id", "response_id", "conversation_id", "file_id", "vector_store_id"}
        def verify(value):
            if isinstance(value, dict):
                if forbidden.intersection(value):
                    raise AssertionError("请求包含旧远程状态字段")
                if value.get("type") in REMOTE_STATE_TYPES:
                    raise AssertionError("请求包含加密推理或远程状态项")
                for v in value.values():
                    verify(v)
            elif isinstance(value, list):
                for v in value:
                    verify(v)
        verify(payload)
        started = time.monotonic()
        row = {"test": label, "endpoint": endpoint, "request_model": model,
               "credential_fingerprint": key_fingerprint, "chain_id": chain_id,
               "remote_state_fields_sent": [], "encrypted_reasoning_sent": False}
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.load(resp)
                row.update(http_status=resp.status, response_model=data.get("model"),
                           response_types=[b.get("type") for b in data.get("content", [])],
                           stop_reason=data.get("stop_reason"), text=text_of(data))
                if data.get("type") == "error" or "error" in data:
                    row["error"] = data.get("error")
                    data = None
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            row.update(http_status=exc.code, error=body[:1800])
            data = None
        except Exception as exc:
            row.update(http_status=None, error=type(exc).__name__ + ": " + str(exc))
            data = None
        row["duration_seconds"] = round(time.monotonic() - started, 2)
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        return data

    chain = "proxy-diagnostic-" + uuid.uuid4().hex
    single = request("single", [{"role": "user", "content": "这是连通性测试，请只回复：OK"}], chain)
    chain = "proxy-diagnostic-" + uuid.uuid4().hex
    messages = [{"role": "user", "content": "请记住测试数字 47，并只回复：已记住"}]
    first = request("multi_first", messages, chain)
    second = None
    if first:
        messages += [{"role": "assistant", "content": replayable(first.get("content", []))},
                     {"role": "user", "content": "刚才的测试数字是多少？只回复数字。"}]
        second = request("multi_second", messages, chain)
    chain = "proxy-diagnostic-" + uuid.uuid4().hex
    tools = [{"name": "add", "description": "将两个测试整数相加。", "input_schema": {
        "type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"], "additionalProperties": False}}]
    messages = [{"role": "user", "content": "必须调用 add 工具计算 19 加 23，收到结果后只回复结果数字。"}]
    call = request("tool_request", messages, chain, tools=tools, tool_choice={"type": "tool", "name": "add"})
    final = None
    tool_calls = [b for b in (call or {}).get("content", []) if b.get("type") == "tool_use"]
    if tool_calls:
        blocks = []
        for tc in tool_calls:
            args = tc["input"]
            if tc["name"] != "add" or not all(isinstance(args.get(k), int) for k in ("a", "b")):
                raise AssertionError("模型返回了非预期测试工具或参数")
            blocks.append({"type": "tool_result", "tool_use_id": tc["id"],
                           "content": str(args["a"] + args["b"])})
        messages += [{"role": "assistant", "content": replayable(call["content"])},
                     {"role": "user", "content": blocks}]
        final = request("tool_result", messages, chain, tools=tools, tool_choice={"type": "auto"})
    passed = bool(single and "OK" in text_of(single) and second and "47" in text_of(second)
                  and tool_calls and final and "42" in text_of(final))
    return {"passed": passed, "model_changed": False, "tests": results,
            "limitation": "仅验证本地中转端点；AgentRouter 内部的 Azure resource/deployment 不在本地可见范围。"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("ANTHROPIC_BASE_URL", "http://127.0.0.1:15721"))
    parser.add_argument("--model", default="claude-fable-5")
    parser.add_argument("--output", default="log/verification/proxy-fresh-chain.json")
    args = parser.parse_args()
    report = run(args.base_url, args.model)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if report["passed"] else 1)
