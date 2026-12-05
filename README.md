# MewHelp · 电商智能客服 Agent

基于「喵喵优选」教学项目整理的可独立运行版本，保留 ch01—ch10 的核心应用链路：流式聊天、LangGraph 编排、ReAct 工具循环、混合检索与重排、多轮上下文、人工确认与中断恢复、MCP 工具、知识审核飞轮、评测，以及 17 类多标签分类训练和 ONNX 部署。

提供两种运行方式：**local 无密钥流程演示**和 **live 真实模型／MySQL／Milvus 接入**。订单、商品、物流及售后数据是演示种子数据；退款功能创建工单，不执行资金退款。本项目尚未实现生产鉴权和真实电商系统接入，适合本机学习、复现和演示。

原教学项目作者：公众号 **@小林coding**；相关站点：xiaolincoding.com、xiaolinnote.com、jianli.xiaolinnote.com。原代码署名保留。本仓库包含独立运行适配、问题修复、评测和本机训练成果，不将课程全部架构声称为从零原创。

## 功能与验收范围

| 能力 | 实现 | 验收情况 |
|---|---|---|
| 流式客服 | HTTP/SSE、多会话、引用、工具事件、用户反馈、结构化提取 | 保留；自动测试及历史真实接口验收 |
| Agent 编排 | 意图路由、指代补全、ReAct 多步工具调用、最大步数约束 | 保留；真实订单→物流、多轮追问已验证 |
| RAG | Markdown 切块、MySQL/Milvus 双写、向量/BM25、RRF、重排、Query 改写与证据自评 | 保留；52 块知识、四策略评测已完成 |
| 动态业务工具 | 订单、库存、现价、工单等工具 | 保留；修复 live 库存/价格误入静态知识路 |
| 人工确认 | 退款选单与表单、建单确认/取消、interrupt/resume、持久化检查点 | 保留；真实接口链路已验证 |
| 上下文 | 滑动窗口、工具消息整理、滚动摘要 | 保留；合成历史专项评测已完成 |
| MCP | 物流/售后两个 Server、动态发现、统一执行、审计 | 保留；独立进程与工具调用已验证 |
| 知识飞轮 | 低置信问题池、标准化查重、待审队列、人工审核后写回知识 | 保留；本机演示流程已验证 |
| 观测与成本 | Langfuse 回调、自部署配置、成本/趋势/校准脚本和页面 | 保留；**完整 Langfuse 自部署栈尚未现场验收** |
| 主题分类 | 17 类多标签、语料处理、RoBERTa 微调、阈值扫描、ONNX 服务、问题池归类 | 本机训练、导出和 8110 接口已验收；部分小类未达效果红线 |

2026-12-05 核对：原教学清单中应迁移文件无未预期缺失，原 `app/`、MCP、SQL 和测试文件均保留；完整回归 **518 passed in 67.96s**，包含显式启用的真实 Milvus 集成测试。另从待发布源码建立不含旧 `.env` 和数据库的干净副本，完成初始化及 **17 项真实 HTTP/SSE local 验收**（复用本机已运行的 MCP 服务）。功能保留不代表所有可选外部服务均已上线或模型回答永远正确。

## 快速开始：无密钥 local 模式

准备 Python 3.12、[uv](https://docs.astral.sh/uv/) 和 Git。macOS/Linux 可直接使用下列命令；Windows 建议在 WSL 中执行 Make 命令。

```bash
git clone https://github.com/dream-kaii/MewHelp.git
cd MewHelp
uv sync --locked --python 3.12
# 已有 .env 时不要覆盖；模板默认是 local。
[ -f .env ] || cp .env.example .env
chmod 600 .env
make init
make dev-start
```

local 使用 SQLite、本地确定性模型替身和持久化检索索引，不需要 Docker 或 API key。后台启动就绪后访问：

- 聊天：<http://127.0.0.1:8000/>
- 管理后台：<http://127.0.0.1:8000/admin>
- API 文档：<http://127.0.0.1:8000/docs>

```bash
make dev-down          # 停止本项目应用与两个 MCP
make dev               # 需要前台运行时使用，Ctrl+C 停止
```

local 用于验证协议、页面和流程；它不是云端模型，不适用于评估真实语义能力、生成训练语料或替代真实评测。受支持的示例：

```text
订单1001的物流到哪了
退货运费由谁承担
查询商品猫粮的库存
订单1001保修期到什么时候
我想退款
猫砂盆漏电了，帮我建个工单跟进
```

## 接入真实服务：live 模式

### 运行分工

| 运行位置 | 服务 | 默认端口 |
|---|---|---|
| Docker | MySQL 8.4 | 本机 3307 → 容器 3306 |
| Docker | Milvus 2.6.22 Standalone，嵌入式 etcd＋本地存储 | 19530、9091 |
| 本机 Python | FastAPI 应用 | 8000 |
| 本机 Python | 物流、售后 MCP | 8101、8102 |
| 本机 Python，可选 | ONNX 主题分类器 | 8110 |
| 云端 API | 聊天、嵌入、重排 | 按供应商配置 |

Compose 将 MySQL 内存上限设为 1 GiB、Milvus 设为 4 GiB；容器只绑定本机地址。数据保存在命名卷中，正常 `infra-down` 不删除数据卷。

### 1. 配置 `.env`

从 `.env.example` 创建配置，填写自己的密钥及数据库密码，不要提交 `.env`：

```dotenv
MEWHELP_MODE=live
CHAT_MODEL=your_model_name
CHAT_BASE_URL=https://your_openai_compatible_endpoint/v1
CHAT_API_KEY=your_chat_key
EMBED_API_KEY=your_embedding_key
RERANK_API_KEY=your_reranking_key
MYSQL_ROOT_PASSWORD=your_root_password
MYSQL_PASSWORD=your_database_password
DATABASE_URL=mysql+asyncmy://mewhelp:your_database_password@127.0.0.1:3307/mewhelp
TEST_DATABASE_URL=mysql+asyncmy://mewhelp:your_database_password@127.0.0.1:3307/mewhelp_test
CHECKPOINTER_DB_PATH=data/live/checkpoints.sqlite
MILVUS_URI=http://127.0.0.1:19530
```

数据库 URL 中的特殊字符需要 URL 编码，且密码须与 Compose 配置一致。测试必须使用独立测试库，不能指向业务库。

历史已验证的模型组合为聊天 `qwen3.7-flash`、嵌入 `BAAI/bge-m3`（1024 维）、重排 `BAAI/bge-reranker-v2-m3`。聊天上游需支持工具调用、流式响应和结构化输出；填供应商实际认可的模型名称及地址。嵌入、重排使用各自的配置，不共享聊天地址。

本项目测试千问时设置 `CHAT_ENABLE_THINKING=false`，避免开启思考后遗漏结构化工具结果；其他供应商按能力选择是否设置。API 凭据、额度和模型可用性由使用者自行准备。

### 2. 启动基础设施并初始化

先启动 Docker Desktop 或 Docker Engine：

```bash
make infra-up
# 首次空库迁移；已有业务库先备份，不要盲目重复 ALTER。
make db-migrate
make kb-build
make kb-vectorize
make dev-start
```

`db-migrate` 负责 SQL 迁移与种子初始化，Compose 不再自动执行 SQL。已有表但缺迁移记录时会明确拒绝自动接管，需要先核对或使用新空库。

```bash
curl http://127.0.0.1:8000/readyz
make smoke-rag
```

`/readyz` 检查数据库、索引、MCP 和图就绪，不证明 API key 可用或回答质量达标；历史固定的 `real_model_verified` 字段也不能代替真实模型调用验证。

暂停使用：

```bash
make classifier-down   # 仅启动过可选分类器时使用
make dev-down
make infra-down
```

## 页面与代码入口

| 页面 | 功能 |
|---|---|
| `/` | 聊天、会话、引用、工具事件及中断续跑 |
| `/kb` | 知识录入、预览、向量化、检索、挖掘暂存审核 |
| `/review` | 飞轮问题与召回快照、人工通过或驳回 |
| `/rag-eval` | RAG 评测报告与忠实度个案 |
| `/observability` | 观测、成本、趋势和置信度校准产物 |
| `/topics` | 问题池主题分布 |
| `/acceptance` | 分类器语料、训练、阈值、导出及错例 |

| 目录 | 职责 |
|---|---|
| `app/graph/` | 图状态、节点、条件分流与退款子流程 |
| `app/core/` | 模型接入、检索、指代、上下文、证据置信度和飞轮 |
| `app/tools/`、`mcp_servers/` | 内置/MCP 工具、注册发现、统一执行及审计 |
| `app/kb/`、`app/db/`、`sql/` | 知识处理、存储、迁移和演示种子 |
| `app/api/`、`app/static/` | API 与页面 |
| `scripts/`、`tests/` | 离线任务、训练评测、运行管理和回归测试 |
| `data/kb/` | 随源码提供的知识材料 |

## 验证与评测

```bash
make test                       # 需独立测试库；默认跳过5项真实Milvus测试
uv run --locked pytest --run-milvus -q --tb=short
make verify-local               # 仅对正在运行的local模式执行真实HTTP/SSE验收
make eval-agent
make eval-ch05
make eval-ch06
make eval-ch07
make eval-ch08
make eval-rag                   # live云端调用会产生费用
make flywheel                   # 问题池标准化归并到待审队列
```

本机历史实测概要如下，范围及限制见 [评测结果说明](docs/evaluation-results.md)：

| 指标 | 结果 | 范围 |
|---|---|---|
| Recall@5 / MRR | 98.4% / 0.893 | 原版知识库，240道可回答题，混合检索＋重排 |
| 答案要点覆盖度 | 97.0% | 同上，模型评分 |
| 人工抽样幻觉率 | 2/23＝8.70% | 单名用户实际审核，非全量总体结论 |
| 证据链误放 / 误拦 | 3.33% / 10.42% | 300题组件评测，不是完整客服正确率 |
| 摘要关键信息命中 | 78/80＝97.5% | 10组40轮合成历史回放 |
| 无历史指代优化 | 模型调用125→95，减少24% | 六场景共30个固定首轮请求 |
| 完整响应均值 | 15.15→12.21秒 | 先后单并发观测，非稳定生产提速承诺 |
| 主题分类 micro-F1 | 88.79%→93.12% | 固定92条合成弱标注题，同权重阈值对照 |
| ONNX标签一致性 | 92/92 | 与PyTorch及实际HTTP接口均一致 |

## 主题分类器：训练到部署

分类器在后台批量处理已归并的问题，不进入实时聊天主链路。新克隆不包含本机训练数据和约390 MiB的权重，需要自行生成、审核并训练：

```bash
uv sync --locked --group ml
make ch10-golden        # 检查当前上游的预标注能力
make ch10-corpus        # 脱敏、去重、模拟补足、模型复标及分歧隔离
# 检查corpus_labeled.jsonl与corpus_quarantine.jsonl，抽样复核标签。
make ch10-dataset       # 划分80/10/10；近似复制检查；只增强训练集
make ch10-train         # RoBERTa全参数微调，验证集选权重与阈值
make ch10-eval          # 固定测试集评测，不按测试分数反向挑阈值
make ch10-export        # ONNX导出、数值及标签一致性检查
make classifier-up
make ch10-threshold-scan
make classify-pool     # 不足默认批量时可用 make classify-pool FORCE=1
```

流水线保留弱标注与分歧记录；两次模型标签一致不是人工金标。数据集在 `data/ch10/dataset/`，权重在 `data/ch10/model/`，ONNX产物在 `data/ch10/onnx/`。部分步骤需下载预训练模型、调用真实模型或使用ML依赖。

历史92题成绩未全量人工复核；商品信息、保修维修未过预设红线，“其他”仅1条且未命中。ONNX导出是运行格式转换，没有进行量化压缩，也不代表自动提高F1。

## 可选 Langfuse

代码保留回调与完整Compose配置，但本机尚未部署验收整套Langfuse。创建独立 `.env.langfuse`，按照 `.env.langfuse.example` 替换全部占位符；不要覆盖业务 `.env`。执行 `make langfuse-up` / `make langfuse-down` 管理独立服务组。业务回调还需填写 `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_BASE_URL`；local模式不发送观测。

## 数据、日志与发布边界

仓库提供源代码、SQL/种子、知识材料、配置模板及测试；不提交真实 `.env`、密钥、数据库、会话、检查点、备份、原始运行日志、个人目录快照、训练数据或模型权重。`log/` 与运行产物会在执行时生成，GitHub上的空白评测页表示尚未在新环境生成报告。

正常启动和初始化不清空业务数据；`make kb-reset CONFIRM=YES` 是显式破坏性操作，只有确认需要清库并已备份时才使用。当前后台没有生产权限隔离，只应绑定可信本机环境。

历史迁移与验证过程见 [MIGRATION.md](MIGRATION.md) 和 [VERIFICATION.md](VERIFICATION.md)。这些记录中引用的本机备份、日志和原始证据不随Git发布，当前功能状态以本README及可复现命令为准。
