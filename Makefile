# Python 强制 UTF-8。中文 Windows 默认 GBK,读本仓库里带中文的 markdown / jsonl
# (知识库、评估集)会抛 UnicodeDecodeError。必须在 Python 启动前生效,所以设在这里而不是 .env。
export PYTHONUTF8 = 1

.PHONY: help kb-repatch dev test eval eval-check judge-check seed eval-ch07 eval-agent kb-preview kb-build kb-vectorize kb-mine eval-retrieval seed-conv eval-mining kb-reset milvus-up milvus-down smoke-rag eval-rag smoke-interrupt eval-ch06 mcp-up mcp-down langfuse-up langfuse-down

# 目标一多就记不住谁要什么前置条件,带 ## 注释的挑出来列一遍
help:  ## 列出带说明的目标
	@grep -E '^[a-z][a-z0-9-]*:.*?## ' $(MAKEFILE_LIST) \
	  | sed 's/:.*## /\t/' | sort | awk -F'\t' '{printf "  %-22s %s\n", $$1, $$2}'

# ch09: Langfuse 自部署观测栈(web:3000 + worker + postgres + clickhouse + redis + minio)
# -p 独立 project 名:不加会与主 compose 同落 mewhelp project,两边的 minio 服务同名相撞
langfuse-up:
	docker compose --env-file .env.langfuse -p mymewhelp-langfuse -f docker-compose.langfuse.yml up -d
	@printf '%s\n' "Langfuse: http://127.0.0.1:3000；使用独立 .env.langfuse 中的凭据"

langfuse-down:
	docker compose --env-file .env.langfuse -p mymewhelp-langfuse -f docker-compose.langfuse.yml down

calibrate-confidence:  ## ch09 置信度阈值校准(需 milvus + 上游可调通 + 知识库已建)
	PYTHONPATH=. uv run python scripts/calibrate_confidence.py

flywheel:  ## ch09 飞轮批处理:问题池 → 标准化查重 → 待审队列(需 mysql + 聊天上游)
	PYTHONPATH=. uv run python scripts/flywheel_pipeline.py

flywheel-samples:  ## ch09 标准化查重 prompt 标注样例验证(通过率 ≥ 80%)
	PYTHONPATH=. uv run python scripts/validate_flywheel_samples.py

eval-flywheel:  ## ch09 评估流水线:复用 ch04 评估集,落 eval_runs 连趋势(TRIGGER=手动|定时)
	PYTHONPATH=. uv run python scripts/eval_flywheel.py --triggered-by $(or $(TRIGGER),手动)

cost-report:  ## ch09 按意图 token 账(需 Langfuse 在跑;DAYS=窗口天数)
	PYTHONPATH=. uv run python scripts/cost_by_intent.py --days $(or $(DAYS),7)

# ch10: 主题分类器(数据→训练→评测→ONNX→旁路批量归类)
ch10-golden:  ## ch10 预标 prompt 黄金样例验证(通过率 ≥ 80% 才放行批量预标;需聊天上游)
	PYTHONPATH=. uv run python scripts/ch10/validate_golden.py

ch10-corpus:  ## ch10 语料流水线:捞池→清洗→预标→模拟补足→导出人工抽审(需 mysql + 聊天上游)
	PYTHONPATH=. uv run python scripts/ch10/build_corpus.py

ch10-dataset:  ## ch10 分层划分 80/10/10 + 训练集增强(需聊天上游)
	PYTHONPATH=. uv run python scripts/ch10/build_dataset.py

ch10-train:  ## ch10 RoBERTa-wwm-ext 全参微调(MPS/CUDA/CPU 自适应,重依赖走 ml 组)
	PYTHONPATH=. uv run --group ml python scripts/ch10/train.py

ch10-eval:  ## ch10 测试集评测:每类 P/R/F1 + 混淆矩阵 + 容错红线 + 判错样本导出
	PYTHONPATH=. uv run --group ml python scripts/ch10/evaluate.py

ch10-export:  ## ch10 导出 ONNX 并校验与 torch 预测完全一致
	PYTHONPATH=. uv run --group ml python scripts/ch10/export_onnx.py

ch10-threshold-scan:  ## ch10 阈值扫描重演:九候选线各算一遍 micro-F1(需 :8110)
	PYTHONPATH=. uv run python scripts/ch10/scan_threshold_replay.py

classifier-up:  ## ch10 推理服务 :8110(缺模型时明确失败)
	uv run --locked python -c "from pathlib import Path; p=Path('data/ch10/onnx'); missing=[n for n in ('model.onnx','tokenizer.json','threshold.json') if not (p/n).is_file()]; assert not missing, '分类器缺少真实模型文件：'+', '.join(missing)"
	uv run --locked --group ml python -m scripts.manage start --services classifier

classifier-down:
	uv run --locked python -m scripts.manage stop --services classifier

classify-pool:  ## ch10 旁路批量归类:攒够一批归一次,写 topic_classifications(需 :8110;FORCE=1 不足一批也跑)
	PYTHONPATH=. uv run python scripts/ch10/classify_pool.py $(if $(FORCE),--force,)

dev:  ## 前台启动应用和两台 MCP(local 无需 Docker)
	bash ./scripts/dev.sh

dev-start:  ## 后台启动，等待真实就绪
	uv run --locked python -m scripts.manage start

dev-down:  ## 仅停止当前项目记录的服务
	uv run --locked python -m scripts.manage stop

init:  ## 初始化数据库并构建知识索引(幂等)
	uv run --locked python -m scripts.init_db
	uv run --locked python -m scripts.build_kb
	uv run --locked python -m scripts.vectorize_kb

verify-local:  ## 通过真实 HTTP/SSE 验证核心功能(需 make dev)
	uv run --locked python -m scripts.verify_local

mcp-up:
	uv run --locked python -m scripts.manage start --services mcp

mcp-down:
	uv run --locked python -m scripts.manage stop --services mcp

infra-up:  ## 独立启动 live 基础设施(需 Docker；不会初始化 SQL)
	docker compose -p mymewhelp-infra up -d

infra-down:
	docker compose -p mymewhelp-infra down

db-migrate:  ## live 独立库 SQL 迁移(已有无记录库会拒绝自动接管)
	uv run --locked python -m scripts.init_db --migrate

# ch04: Milvus Standalone 起停 + RAG 冒烟 + 四策略评估
milvus-up:
	docker compose -p mymewhelp-infra up -d milvus-standalone
	@echo "等待 Milvus 就绪(healthz)..."; \
	for i in $$(seq 1 60); do \
	  curl -sf http://localhost:9091/healthz >/dev/null 2>&1 && echo "Milvus OK" && exit 0; \
	  sleep 3; done; echo "Milvus 未就绪" && exit 1

milvus-down:
	docker compose -p mymewhelp-infra stop milvus-standalone

smoke-rag:
	PYTHONPATH=. uv run python scripts/smoke_milvus_bm25.py
	PYTHONPATH=. uv run python scripts/smoke_rerank.py

eval-check:  ## ch04 评估集自检(ground truth 可命中 + 要点逐字可查;需 Milvus)
	PYTHONPATH=. uv run python scripts/validate_eval_ch04.py

eval-rag:  ## 四策略评估(SKIP_GEN=1 只跑确定性两段,裁判上游挂了时用)
	PYTHONPATH=. uv run python scripts/eval_ch04.py $(if $(SKIP_GEN),--skip-gen,)

# 拿人工处置过的编造个案台账回头考裁判:改完裁判提示词跑这个,不必重跑整轮评估
judge-check:  ## 忠实度裁判回归(重放台账个案的证据+答案,和人工处置对齐率)
	PYTHONPATH=. uv run python scripts/judge_check.py

seed:
	uv run --locked python -m scripts.init_db --seed faq

test:
	MEWHELP_MODE=live LANGSMITH_TRACING=false uv run --locked pytest -ra

eval:
	uv run python scripts/eval_extract.py

eval-agent:
	uv run python scripts/eval_agent.py

eval-ch05:
	uv run python scripts/eval_ch05.py

smoke-interrupt:  ## ch06 interrupt/resume/astream 中断 surface 红线冒烟
	uv run python scripts/smoke_interrupt.py

eval-ch06:  ## ch06 四验收端到端评估(需全服务起 + 已应用 sql/ch06-ticket-type.sql)
	uv run python scripts/eval_ch06.py

kb-preview:
	PYTHONPATH=. uv run python scripts/show_kb.py

kb-build:
	PYTHONPATH=. uv run python scripts/build_kb.py

kb-vectorize:
	PYTHONPATH=. uv run python scripts/vectorize_kb.py

# 改完 data/kb/*.md 只重嵌改动的那几块(整库重建会清掉飞轮写回的块,补库犯不上)
kb-repatch:
	PYTHONPATH=. uv run python scripts/kb_repatch.py

kb-mine:
	PYTHONPATH=. uv run python scripts/mine_knowledge.py

eval-retrieval:
	PYTHONPATH=. uv run python scripts/eval_retrieval.py

seed-conv:
	uv run --locked python -m scripts.init_db --seed conversations

eval-mining:
	PYTHONPATH=. uv run python scripts/eval_mining.py

# 干净重建知识库:清 MySQL 两表 + drop Milvus collection(ch04 Standalone 无独占锁,app 可不停)
kb-reset:
	uv run --locked python -m scripts.reset_kb $(if $(filter YES,$(CONFIRM)),--confirm,)

eval-ch07:
	uv run python -m scripts.eval_ch07

eval-ch08:  ## ch08 验收样例端到端(需 make dev 全服务 + MCP Server 在跑 + 已应用 sql/ch08-ddl.sql)
	uv run python -m scripts.eval_ch08
