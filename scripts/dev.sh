#!/usr/bin/env bash
# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
# 单入口拉起 FastAPI 应用(:8000);三组上游各自直连,没有网关进程
set -euo pipefail
cd "$(dirname "$0")/.."

# Python 强制 UTF-8。中文 Windows 默认编码是 GBK,读本仓库里带中文的 markdown / jsonl
# (知识库、评估集)会抛 UnicodeDecodeError。这个变量必须在 Python 启动前设好,写进 .env 太晚。
export PYTHONUTF8=1

if [ ! -f .env ]; then
  echo "缺少 .env，请从 .env.example 新建配置；local 模式可保留占位符" >&2
  exit 1
fi

# 配置交给 pydantic 读取，不把 .env 当 Shell 脚本执行。
exec uv run --locked python -m scripts.manage run
