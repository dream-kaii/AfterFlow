"""只管理当前项目启动的进程；不按通用进程名终止其他项目。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from app.config import PROJECT_ROOT, settings

ROOT = PROJECT_ROOT
GROUPS = {"all": [("logistics", 8101, "mcp_servers/logistics_server.py"),
                   ("aftersales", 8102, "mcp_servers/aftersales_server.py"),
                   ("app", settings.app_port, None)],
          "mcp": [("logistics", 8101, "mcp_servers/logistics_server.py"),
                  ("aftersales", 8102, "mcp_servers/aftersales_server.py")],
          "classifier": [("classifier", 8110, "scripts/ch10/serve.py")]}


def ledger(group):
    return ROOT / "data" / f"runtime-{group}.json"


def owned_process(pid):
    check = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    command = check.stdout.strip()
    return str(ROOT) in command and ("scripts.manage" in command or "uvicorn" in command
                                     or "mcp_servers/" in command or "scripts/ch10/serve.py" in command)


def available(port):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def services_ready(group):
    if any(available(port) for _, port, _ in GROUPS[group]):
        return False
    try:
        if group == "mcp":
            from app.tools.registry import get_all_specs
            specs = asyncio.run(asyncio.wait_for(get_all_specs(), timeout=10))
            return {"query_logistics", "query_warranty", "query_return_status"} <= {s.name for s in specs}
        port = settings.app_port if group == "all" else 8110
        route = "/readyz" if group == "all" else "/healthz"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}{route}", timeout=15) as response:
            body = json.load(response)
            return response.status == 200 and (body.get("ok") is True if group == "all" else True)
    except Exception:
        return False


def stop(group):
    path = ledger(group)
    if not path.exists():
        print("没有当前项目的进程记录：", group)
        return
    data = json.loads(path.read_text())
    if data.get("project") != str(ROOT):
        raise RuntimeError("进程记录不属于当前项目，拒绝终止")
    manager = data.get("manager_pid")
    if manager and manager != os.getpid() and owned_process(manager):
        os.kill(manager, signal.SIGTERM)
        for _ in range(350):
            if not path.exists():
                print("已停止当前项目：", group)
                return
            time.sleep(.1)
    stopped = []
    for process in data.get("children", []):
        pid = process["pid"]
        if owned_process(pid):
            try:
                os.kill(pid, signal.SIGTERM)
                stopped.append(pid)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 15
    while any(owned_process(pid) for pid in stopped) and time.monotonic() < deadline:
        time.sleep(.1)
    for pid in stopped:
        if owned_process(pid):
            os.kill(pid, signal.SIGKILL)
    path.unlink(missing_ok=True)
    print("已停止当前项目记录的进程：", group)


def configured_live():
    fields = {"CHAT_MODEL": settings.chat_model, "CHAT_BASE_URL": settings.chat_base_url,
              "CHAT_API_KEY": settings.chat_api_key, "EMBED_API_KEY": settings.embed_api_key,
              "RERANK_API_KEY": settings.rerank_api_key, "DATABASE_URL": settings.database_url}
    missing = [name for name, value in fields.items() if not value or "your_" in value or value == "sk-xxx"]
    if missing:
        raise RuntimeError("live 模式尚未配置：" + ", ".join(missing))


def run(group):
    os.chdir(ROOT)
    ports = GROUPS[group]
    conflicts = [port for _, port, _ in ports if not available(port)]
    if conflicts:
        raise RuntimeError("端口已被占用，不会停止现有服务：" + ", ".join(map(str, conflicts)))
    if settings.mewhelp_mode == "live" and group == "all":
        configured_live()
    if group == "classifier":
        directory = ROOT / "data/ch10/onnx"
        missing = [name for name in ("model.onnx", "tokenizer.json", "threshold.json") if not (directory / name).is_file() or not (directory / name).stat().st_size]
        if missing:
            raise RuntimeError("分类器缺少真实模型文件：" + ", ".join(missing))
    if group == "all" and settings.mewhelp_mode == "local":
        from scripts.init_db import initialize
        from scripts.build_kb import main as build
        from scripts.vectorize_kb import main as vectorize
        from app.db.base import engine
        async def prepare():
            try:
                await initialize()
                await build()
                await vectorize()
            finally:
                await engine.dispose()
        asyncio.run(prepare())
    (ROOT / "log").mkdir(exist_ok=True)
    (ROOT / "data").mkdir(exist_ok=True)
    stopping = False
    children = []
    handles = []
    path = ledger(group)
    def request_stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    try:
        for name, port, script in ports:
            argv = [sys.executable, str(ROOT / script)] if script else [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", str(ROOT), "--host", "127.0.0.1", "--port", str(port)]
            handle = (ROOT / "log" / f"{name}.log").open("a", encoding="utf-8")
            handles.append(handle)
            env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1", "LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"}
            if script:
                env["PORT"] = str(port)
            child = subprocess.Popen(argv, cwd=ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT)
            children.append((name, port, child))
        path.write_text(json.dumps({"project": str(ROOT), "manager_pid": os.getpid(),
                        "ready": False,
                        "children": [{"name": name, "pid": child.pid, "port": port} for name, port, child in children]}, indent=2) + "\n")
        deadline = time.monotonic() + 60
        while not stopping:
            failed = [(name, child.returncode) for name, _, child in children if child.poll() is not None]
            if failed:
                raise RuntimeError(f"子服务退出：{failed}；详情见 log/<服务名>.log")
            if services_ready(group):
                break
            if time.monotonic() > deadline:
                raise RuntimeError("启动就绪检查超时，详情见 log/；未将仅监听端口视为成功")
            time.sleep(.25)
        if not stopping:
            data = json.loads(path.read_text())
            data["ready"] = True
            path.write_text(json.dumps(data, indent=2) + "\n")
            print(f"已就绪：{group}，模式={settings.mewhelp_mode}，端口={[port for _, port, _ in children]}", flush=True)
        while not stopping:
            for name, _, child in children:
                if child.poll() is not None:
                    raise RuntimeError(f"{name} 异常退出：{child.returncode}")
            time.sleep(.25)
    finally:
        for _, _, child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for _, _, child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        for handle in handles:
            handle.close()
        path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["run", "start", "stop"])
    parser.add_argument("--services", choices=GROUPS, default="all")
    parser.add_argument("--project-root", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.project_root and Path(args.project_root).resolve() != ROOT:
        raise RuntimeError("启动参数不属于当前项目")
    if args.action == "run":
        if not args.project_root:
            os.execv(sys.executable, [sys.executable, "-m", "scripts.manage", *sys.argv[1:],
                                     "--project-root", str(ROOT)])
        run(args.services)
    elif args.action == "stop":
        stop(args.services)
    else:
        path = ledger(args.services)
        if path.exists() and owned_process(json.loads(path.read_text()).get("manager_pid", -1)):
            raise RuntimeError("当前项目该服务组已运行")
        (ROOT / "log").mkdir(exist_ok=True)
        with (ROOT / "log" / f"manager-{args.services}.log").open("a") as output:
            child = subprocess.Popen([sys.executable, "-m", "scripts.manage", "run", "--services", args.services,
                                      "--project-root", str(ROOT)],
                                     cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            deadline = time.monotonic() + 75
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError("启动失败，详情见 manager 日志")
                if path.exists():
                    try:
                        data = json.loads(path.read_text())
                    except json.JSONDecodeError:
                        data = {}
                    if data.get("manager_pid") == child.pid and data.get("ready"):
                        print("服务组已就绪：", args.services)
                        return
                time.sleep(.25)
            raise RuntimeError("启动超时，详情见 manager 日志")
        except BaseException:
            child.terminate()
            try:
                child.wait(timeout=35)
            except subprocess.TimeoutExpired:
                if owned_process(child.pid):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            raise


if __name__ == "__main__":
    main()
