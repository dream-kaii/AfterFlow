# 项目迁移交接报告

## 1. 原始目标

将企业级 Agent 教学项目整理为可独立安装、配置、启动和验证的最终功能项目。

- **源目录**：`/Users/kaii/MyProjects/MewHelp/MEWHELP python`
- **目标目录**：`/Users/kaii/MyProjects/MewHelp/MyMewHelp`

原始要求包括：

1. 不修改、删除或移动源目录中的文件。
2. 先分析 README、配置、依赖、启动脚本、主要代码和 Git 历史，再迁移。
3. 复用最终功能对应的实现，不从零重写、不做无关重构。
4. 排除已经确认的教学实验、废弃代码和重复实现。
5. 缺少真实密钥、外部服务或模型文件时，使用占位符或最小本地替代方案继续搭建。
6. 保留原来的页面、接口、LangGraph 调用链、业务工具、数据库初始化、RAG 处理和分类器脚本。
7. 生成配置模板、README、MIGRATION 和验证记录。
8. 必须实际安装、启动、检查路由并验证典型链路，不能将“复制完成”称为“运行成功”。

**当前任务尚未完成。依赖安装、数据库和知识索引初始化，以及一批原测试已经通过，但没有实际启动完整应用。**

## 2. 已完成的工作

### 2.1 只读分析源项目

已阅读或检查：

- README、DEPLOY、Makefile、配置模板。
- `pyproject.toml`、`uv.lock`。
- 主 Compose 和 Langfuse Compose。
- FastAPI 入口、配置、数据库模型和连接代码。
- LangGraph 构建、运行时和主要节点。
- 聊天模型、嵌入、重排、检索、指代消解、Query 改写、证据检查。
- 工具实现、业务模拟数据、MCP 相关实现。
- SQL 种子、测试初始化及部分测试。
- 分类器服务、训练和推理相关说明。
- 各章设计文档，用于核对最终实现和教学实验的区别。

已确认：

- 最终主应用入口是 `app.main:app`。
- 原启动命令是 `make dev`。
- 原启动脚本会启动 Docker 依赖、两台 MCP，然后运行 Uvicorn。
- 两台 MCP 分别提供物流及售后查询。
- 分类器是可选的旁路服务，不参与实时聊天主链路。
- 当前源码是按章节累积的一套应用，不是十个独立版本。
- 源目录没有 `.git`，无法读取实际提交历史。Git 检查返回：

  ```text
  fatal: not a git repository (or any of the parent directories): .git
  ```

最终调用链：

1. 聊天页调用 `/api/chat`，评估和程序调用可使用 `/api/agent`。
2. 会话、用户消息写入业务数据库。
3. LangGraph 执行指代消解和意图识别。
4. 分流到：
   - 订单、物流、人工跟进：ReAct Agent 和工具执行引擎。
   - 商品知识：改写、混合检索、重排、证据检查、回答或拒答。
   - 退款、售后：订单确认、必要时 interrupt/resume、政策检索、退款工单选项。
   - 投诉、闲聊：固定话术和可选动作。
5. 保存回复、工具审计和图检查点。

此外保留知识录入、审核、数据飞轮、RAG 评估、观测成本、主题分布和分类器验收页面。

**原业务边界**：订单、商品、物流和售后查询是模拟数据；退款接口创建退款工单，不执行真实支付退款。

### 2.2 检查目标目录并复制最终代码

首次检查目标目录为空，因此没有执行清空、删除或回滚。

复制前再次检查目标目录仍为空，随后使用 Python 复制，未移动源文件。

结果：

```text
源文件 295 排除 28 已复制 267
```

已复制：

- 完整 `app/`
- `mcp_servers/`
- 保留的 `scripts/`，包括 `scripts/ch10/`
- `sql/`
- `tests/`及其评估样例
- 六份 `data/kb/*.md`
- `pyproject.toml`
- `uv.lock`
- Makefile、启动脚本、Compose、Git 忽略和行尾配置

已排除：

- `docs/superpowers/`：教学设计和实施文档，不是运行依赖。
- `scripts/bare_agent_loop.py`：教学手写 Agent 循环。
- `scripts/smoke_langgraph.py`：临时图结构实验。
- `scripts/demo_ch08_promotions.py.txt`：手工复制安装后再删除的工具扩展示例。
- 源 README、DEPLOY：准备由目标版文档替代，**替代文档尚未生成**。
- 源 `.env.example`：已改为生成新的配置模板。
- `.DS_Store`。

历史评估报告没有放入目标项目的活动报告目录，而是移到：

[reference/source-reports/](reference/source-reports/)

这样可以避免后台页面把源项目的历史成绩当作目标项目的新验证结果。

创建了：

[reference/source-manifest.json](reference/source-manifest.json)

作用：

- 记录源目录路径。
- 记录全部 295 个源文件的 SHA-256。
- 记录排除文件清单。

复制前记录的源目录整体指纹为：

```text
SOURCE_FILE_COUNT 295
SOURCE_SHA256 085a2118922343516432b70b6484cd03a3381e64b5078590f3fa7bfaa6370a2e
```

**尚未执行迁移后的最终源文件指纹复核。**

### 2.3 安装原锁定依赖

在目标目录执行：

```bash
uv sync --locked --python 3.12
```

结果：退出码 **0**。

- 使用 Python **3.12.15**。
- 创建目标目录自己的 `.venv/`。
- 安装 **103 个包**。
- 解析 **155 个包**。
- 没有改动 `pyproject.toml` 或 `uv.lock`。

安装日志已保留：

[log/verification/01-install.log](log/verification/01-install.log)

主要实际安装版本：

| 依赖 | 版本 |
|---|---|
| FastAPI | 0.139.0 |
| LangChain | 1.3.13 |
| langchain-openai | 1.3.5 |
| LangGraph | 1.2.9 |
| langgraph-checkpoint-sqlite | 3.1.0 |
| MCP | 1.28.1 |
| pymilvus | 3.0.0 |
| milvus-lite | 3.0 |
| SQLAlchemy | 2.0.51 |
| Uvicorn | 0.51.0 |
| pytest | 9.1.1 |
| pytest-asyncio | 1.4.0 |

未安装或验证可选 `ml` 依赖组。

### 2.4 验证原配置缺失错误

在创建目标 `.env` 前执行：

```bash
env -u CHAT_MODEL -u CHAT_BASE_URL -u CHAT_API_KEY \
    -u EMBED_API_KEY -u RERANK_API_KEY \
    .venv/bin/python -c 'import app.config'
```

结果：退出码 **1**。

这是原配置必填项缺失导致的预期失败，日志保存于：

[log/verification/02-original-config.log](log/verification/02-original-config.log)

### 2.5 修改配置、路径和 SQLite 兼容性

#### [app/config.py](app/config.py)

修改内容：

- 添加 `PROJECT_ROOT`。
- `.env` 改为从项目根目录读取，而非依赖调用者当前工作目录。
- 新增：
  - `MEWHELP_MODE`
  - `LOCAL_INDEX_PATH`
  - `APP_PORT`
- `MEWHELP_MODE` 代码默认值是 `live`；目标 `.env` 配置为 `local`。
- SQLite 数据库相对路径解析为项目根目录下的绝对路径。
- 检查点和本地索引路径同样进行解析。
- MySQL 默认连接由教学 `root:root@3306` 改为占位符账号密码和端口 `3307`。

验证：

- 已通过后续 SQLite 初始化和首轮测试的配置加载。
- 尚未添加专门的路径、模式和 live 占位符校验回归测试。

#### [app/db/models.py](app/db/models.py)

修改内容：

```python
_ID = BigInteger().with_variant(Integer, "sqlite")
```

所有自增主键改用 `_ID`：

- MySQL 保持 BigInteger。
- SQLite 使用 Integer，保证自增主键可工作。

验证：

- SQLite 建表、数据写入和首轮数据库相关测试通过。

#### [app/graph/runtime.py](app/graph/runtime.py)

修改内容：

- 初始化 AsyncSqliteSaver 前创建检查点父目录。

验证：

- 部分原运行时测试通过。
- 完整 FastAPI lifespan 和实际持久化检查点启动尚未验证。

#### [tests/conftest.py](tests/conftest.py)

修改内容：

- SQLite 测试使用独立内存数据库和最终 ORM 建表。
- 保留 MySQL SQL 建表分支。
- MySQL 测试拒绝使用业务库或不包含 `test` 的数据库名。
- SQL 初始化清单补入 `ch06-ticket-type.sql`。

验证：

- 首轮测试使用 SQLite 分支通过。
- MySQL 分支未验证。

#### [tests/test_db_conn.py](tests/test_db_conn.py)

修改内容：

- 将 MySQL 专用 `SHOW TABLES` 改为 SQLAlchemy inspector，兼容 SQLite。

验证：

- 首轮测试通过。

### 2.6 创建占位配置

创建：

- [.env.example](.env.example)
- `.env`
- [.python-version](.python-version)

实际执行：

```bash
cp .env.example .env
chmod 600 .env
```

`.python-version` 内容：

```text
3.12
```

`.env` 配置：

- `MEWHELP_MODE=local`
- SQLite 业务库、测试库、检查点和索引。
- 聊天模型、地址、三组 API key 使用占位符。
- Langfuse 三项留空。
- 禁用 LangSmith/LangChain tracing 的配置项。

**没有把本机实际模型密钥复制进目标项目 `.env`。**

### 2.7 创建本地演示适配器

#### [app/local/__init__.py](app/local/__init__.py)

标明本地适配器用于无密钥演示，不代表真实模型或外部业务服务。

#### [app/local/search.py](app/local/search.py)

创建内容：

- 1024 维字词哈希向量。
- 本地相关性计算。
- SQLite 持久化索引 `LocalIndex`。
- BM25 检索。
- 向量检索。
- RRF 混合结果合并。
- 集合建立、写入、计数和删除。
- 每次数据库连接通过上下文管理器关闭。

验证：

- 知识库向量化写入成功。
- 索引计数为 52。
- 尚未通过实际应用请求验证检索结果和排序。
- 没有专门的本地索引回归测试。

#### [app/local/model.py](app/local/model.py)

创建内容：

- 基于 LangChain `BaseChatModel` 的确定性模型替身。
- 支持工具绑定、部分结构化输出、文本流式块和工具调用块。
- 实现有限的：
  - 意图识别。
  - 问题改写。
  - 查询扩写。
  - 字词覆盖证据检查。
  - 售后字段提取。
  - 飞轮标准化。
  - 订单查询后使用真实 MCP 工具名继续查物流。
  - 工单确认流程和退款工单选项。
- 回复带“本地演示，无真实模型”标记。
- 不支持的结构化任务明确抛出 `NotImplementedError`。

验证：

- **尚未实际调用这个模型替身跑完整图。**
- 首轮测试显式使用 `MEWHELP_MODE=live`，因此不能视为验证了本地模型。
- 不得声称它具备真实模型的理解、推理、政策判断或分类准确率。

### 2.8 接入本地适配器

修改：

#### [app/core/llm.py](app/core/llm.py)

- local 模式返回 `LocalChatModel`。
- live 模式保留原 OpenAI 兼容模型客户端和原有结构化输出逻辑。

验证：

- live 分支原测试通过。
- local 分支未完成端到端验证。

#### [app/core/embeddings.py](app/core/embeddings.py)

- local 模式使用哈希嵌入。
- live 模式保持原嵌入接口。

验证：

- 本地知识索引构建通过。

#### [app/core/rerank.py](app/core/rerank.py)

- local 模式使用字词相关性排序。
- live 模式保留原 `/rerank` 调用。

验证：

- live 分支相关原测试通过。
- local 重排未实际通过 HTTP 或完整图验证。

#### [app/kb/milvus_client.py](app/kb/milvus_client.py)

- 默认客户端在 local 模式使用 `LocalIndex`。
- live 模式仍使用 MilvusClient。
- 本地集合建立和混合检索分支已接入。
- **显式传 `uri` 时仍返回真实 MilvusClient**，没有伪造真实 Milvus 集成测试通过。

验证：

- 本地写入和计数成功。
- 真实 Milvus 未运行或验证。

#### [app/core/observability.py](app/core/observability.py)

- local 模式禁用 Langfuse。
- live 模式保留配齐三项才启用的逻辑。

验证：

- 首轮测试中的 live 观测逻辑通过。
- 未连接真实 Langfuse。

### 2.9 创建初始化脚本并实际运行

创建：

[scripts/init_db.py](scripts/init_db.py)

作用：

- SQLite 根据最终 ORM 创建表。
- 重用原 FAQ 和历史会话 SQL 种子。
- 兼容种子中的 `SET NAMES` 和 MySQL 会话变量。
- MySQL 可通过 `--migrate` 按原 SQL 文件顺序应用迁移并记录 `schema_migrations`。
- 提供种子重新执行入口。

实际执行：

```bash
.venv/bin/python -m scripts.init_db
.venv/bin/python -m scripts.build_kb
.venv/bin/python -m scripts.vectorize_kb
```

结果：

```text
业务库初始化完成：sqlite
product-faq.md: 15 块
returns-policy.md: 9 块
after-sales-manual.md: 8 块
product-specs.md: 14 块
member-benefits.md: 3 块
billing-shipping.md: 3 块
共 52 块
本次向量化 52 块；索引现有 52 条
```

已生成本地业务数据库及知识索引：

- `data/mewhelp.sqlite`
- `data/local_knowledge.sqlite`

注意：原向量化脚本输出仍使用“Milvus”字样，但此次实际上写入的是本地 SQLite 索引，**不是已验证真实 Milvus**。

### 2.10 执行首轮原测试

实际命令：

```bash
MEWHELP_MODE=live \
LANGFUSE_PUBLIC_KEY= \
LANGFUSE_SECRET_KEY= \
LANGFUSE_BASE_URL= \
LANGSMITH_TRACING=false \
uv run --locked pytest -q \
  --ignore=tests/kb/test_milvus_hybrid.py \
  --ignore=tests/test_dualwrite.py \
  --ignore=tests/test_dualwrite_ch04.py \
  --junitxml=log/verification/pytest-first.xml
```

结果：

```text
437 passed in 48.11s
```

记录：

- [log/verification/pytest-first.log](log/verification/pytest-first.log)
- [log/verification/pytest-first.xml](log/verification/pytest-first.xml)

解释：

- 测试中的模型调用主要由原测试 mock，不打真实模型。
- 配置模式显式为 live，但测试数据库仍由目标 `.env` 指定 SQLite。
- 三个需要真实 Milvus 的测试文件被显式排除。
- 没有验证完整生产环境。
- 这是首轮结果，不能代替最终修改后的完整回归。

### 2.11 创建健康检查

创建：

[app/api/health.py](app/api/health.py)

接口：

- `/healthz`：图是否初始化、运行模式。
- `/readyz`：数据库、知识索引、MCP 工具发现、图是否可用。

修改：

[app/main.py](app/main.py)

- 挂载健康检查路由。
- local lifespan 调用初始化脚本。
- local 启动输出明确的演示模式警告。

验证：

- **尚未实际启动 Uvicorn 并请求这两个路由。**
- 不能将代码已创建视为健康检查已通过。

### 2.12 创建受控进程管理脚本

创建：

[scripts/manage.py](scripts/manage.py)

作用：

- 管理主应用、物流 MCP、售后 MCP。
- 提供 `run`、`start`、`stop`。
- 服务组为 `all`、`mcp`、`classifier`。
- local 启动前初始化业务库、建知识库并向量化。
- 绑定主应用到 `127.0.0.1`。
- 检查端口冲突，不停止已有服务。
- 保存当前项目进程记录到 `data/runtime-<group>.json`。
- 根据项目路径核对进程，不使用通用 `pkill`。
- live 模式检查关键配置是否仍为占位符。
- 分类器启动前检查真实模型文件。
- 前台运行主服务时使用 `/readyz` 检查就绪。

验证：

- **未执行。**
- 尚未接入 Makefile 或 `scripts/dev.sh`。
- `start` 后台分支目前主要检查监听端口，需要继续核对它是否等待了应用完全就绪。
- 停止、异常退出和子进程回收尚未验证。

### 2.13 临时 API 诊断产物

中间曾按用户要求暂停迁移并排查中转，后来用户明确要求不再处理 API，继续原迁移。现又要求停止操作并生成交接报告。

创建：

[scripts/diagnose_proxy.py](scripts/diagnose_proxy.py)

作用：

- 使用合成文本。
- 保持同一请求模型。
- 创建全新单轮、多轮和工具测试链。
- 不发送旧 response/conversation/file/vector store ID。
- 不回放加密推理状态。
- 从当前进程环境取中转凭据，不写入项目 `.env`。

实际执行：

```bash
python3 -I scripts/diagnose_proxy.py
```

结果：

- 单轮：HTTP 401。
- 多轮首请求：HTTP 401。
- 工具请求：HTTP 401。
- 多轮续请求和工具结果续请求因首请求失败，没有执行。
- 整体退出码 1。

记录：

- [log/verification/proxy-fresh-chain.json](log/verification/proxy-fresh-chain.json)
- [log/verification/proxy-fresh-chain.log](log/verification/proxy-fresh-chain.log)

**没有修复或修改本机全局中转配置，没有更换其模型。此脚本不是业务运行依赖，不应纳入应用默认启动流程。**

## 3. 未完成的工作

### 3.1 完成启动入口改造

当前：

- `scripts/manage.py` 已创建。
- Makefile 和 `scripts/dev.sh` 仍是源项目版本。

下一步：

1. 读取当前 Makefile、`scripts/dev.sh` 和进程管理脚本。
2. 将 `make dev` 接到经过验证的进程管理入口。
3. 移除启动路径中强制 Docker、`source .env` 和通用 `pkill` 的依赖。
4. 保留独立启动外部基础设施的明确命令。

阻塞：

- 没有 Docker，但 local 模式不应依赖它。
- 新启动脚本尚未验证。

### 3.2 验证并修正本地模型和检索链路

当前：

- 本地适配器已实现。
- 本地数据和索引已构建。
- 未用真实 HTTP 请求跑图。

下一步：

1. 添加本地模型和索引回归测试。
2. 实际启动应用及两台 MCP。
3. 测试典型物流输入：

   ```text
   订单 1001 的物流到哪了
   ```

4. 检查实际调用 `query_order` 后再调用 `query_logistics`。
5. 验证 SSE、引用、工单确认、订单选择中断及恢复。
6. 验证低置信度问题落池和人工审核链路。

涉及：

- `app/local/model.py`
- `app/local/search.py`
- `app/core/llm.py`
- `app/kb/milvus_client.py`
- `app/graph/`
- `app/api/`

阻塞：

- 无真实密钥不阻塞本地流程。
- 本地模型尚未证明兼容实际 LangGraph streaming 和结构化输出。

### 3.3 修订数据库迁移和种子管理

当前：

- SQLite 初始化已经运行。
- MySQL 迁移脚本已写，未验证。
- Compose 仍自动挂载全部 SQL 首次初始化。
- 脚本另有 `schema_migrations` 跟踪。

下一步：

- 明确 MySQL 初始化由 Compose 还是迁移脚本负责。
- 防止 Compose 已执行的 ALTER 再被脚本重复执行。
- 验证新库与已有库两种情况。
- 不连接、修改或清理用户现有 3306 MySQL。

涉及：

- `scripts/init_db.py`
- `sql/`
- `docker-compose.yml`

阻塞：

- 当前没有 Docker。
- 未提供本项目独立 MySQL 连接配置。

### 3.4 清理部署配置中的教学默认凭据

当前：

- 新 `.env.example` 使用占位符。
- 原 Compose 和 Makefile 仍含教学默认密码、固定容器名或凭据输出。

下一步：

- 改为环境变量引用和占位符模板。
- 主项目使用独立 Compose project 和端口。
- 服务端口限制为本地绑定。
- Langfuse 使用独立 `.env.langfuse.example`，避免与业务 `DATABASE_URL` 冲突。
- 核对 MinIO 凭据在 MinIO 与 Milvus 两侧一致。

涉及：

- `docker-compose.yml`
- `docker-compose.langfuse.yml`
- Makefile
- 尚未创建的 `.env.langfuse.example`

阻塞：

- 无 Docker，因此只能先静态检查；真实容器启动必须单独验证。

### 3.5 确认分类器功能的缺失状态

当前：

- 保留原 `scripts/ch10/`、分类器接口和验收页面。
- 源项目只提供历史报告，没有训练语料、模型和 ONNX 产物。
- `ml` 依赖组未安装。

下一步：

- 确保主应用在缺模型时仍能启动。
- 验收页正确显示 `missing`，不将参考报告当作当前成功结果。
- 文档列出训练、导出和推理所需命令及文件。
- 不造假训练结果，不用规则分类冒充原 ONNX 分类器。

涉及：

- `scripts/ch10/serve.py`
- `app/api/acceptance.py`
- Makefile
- README

阻塞：

- 缺少真实模型及训练数据。
- 生成训练语料还需要真实聊天模型。

### 3.6 完成最终测试和运行验证

当前：

- 首轮 437 个测试通过。
- 三个真实 Milvus 集成测试文件被排除。
- 未启动主应用。

下一步：

- 将需要外部服务的测试明确标记并记录跳过原因，不能静默忽略。
- 使用最终代码重新跑全部可运行测试。
- 执行实际启动命令。
- 请求全部页面、OpenAPI、`/healthz`、`/readyz`。
- 跑典型 HTTP 和 SSE 链路。
- 验证应用停止及再次启动后的数据、检查点持久化。
- 保存所有失败和修复记录。

### 3.7 生成最终文档

尚未创建：

- `README.md`
- `MIGRATION.md`
- 面向用户的最终验证总结文档

下一步：

- 写明 local 和 live 两种模式。
- 给出已实际验证的安装、初始化、启动、停止、测试命令。
- 记录复用、修改、排除和未验证项。
- 明确本地演示与生产部署之间的边界。

### 3.8 最终完整性与敏感信息检查

尚未完成：

- 对照源 manifest 复核源文件未变。
- 目标文件与源文件差异清单。
- 全项目敏感信息扫描。
- 确认运行不依赖源目录或其他同级项目。
- 最终验收状态判断。

## 4. 当前项目状态

### 源目录是否保持不变

已执行的操作没有修改、删除或移动源文件。

- 分析使用只读操作。
- 复制使用 `shutil.copyfile`。
- 后续 Edit/Write 和运行验证均在目标目录。
- **最终 SHA-256 复核尚未执行，因此应表述为“操作上保持不变，待最终指纹复核”。**

### 目标目录是否已形成独立项目

已形成具备代码、依赖、配置、本地数据库和知识索引的项目骨架。

但仍缺：

- 完成并验证的默认启动流程。
- README 和 MIGRATION。
- 最终回归及完整链路验证。
- 部署配置的最终整理。

因此不能称为已完成的企业级最终交付版本。

### 当前能否安装依赖

**可以。原锁定主依赖和 dev 依赖已经安装成功。**

可选 ML 依赖没有验证。

### 当前能否启动

**没有实际执行完整启动，状态未知。**

- 原 `make dev` 仍会依赖 Docker，本机不具备其前提。
- 新 `scripts/manage.py` 尚未运行。
- 不能声称应用已经启动成功或提供了可用 URL。

### 哪些功能已经实际运行

已实际运行：

- 配置加载。
- SQLite 最终 ORM 建表。
- FAQ 和历史会话种子初始化。
- 六份 Markdown 知识切块。
- 本地哈希向量生成。
- 52 块写入本地持久化索引及计数。
- 首轮 437 个原测试。

### 哪些功能尚未验证

- Uvicorn 和 FastAPI lifespan 完整启动。
- 实际页面访问与浏览器操作。
- `/healthz`、`/readyz`。
- 本地模型通过 HTTP 驱动完整 LangGraph。
- 真实 MCP 进程与主应用联合运行。
- 物流完整查询链。
- SSE、interrupt/resume、工单确认、退款表单。
- 本地 RAG 问答和引用。
- 完整数据飞轮。
- 真实聊天、嵌入、重排服务。
- MySQL、Milvus、Langfuse 容器。
- ONNX 分类器和训练流水线。
- 重启持久化、最终进程停止和回收。

## 5. 配置和环境变量

### 5.1 当前 local 配置

```dotenv
MEWHELP_MODE=local
APP_PORT=8000
DATABASE_URL=sqlite+aiosqlite:///data/mewhelp.sqlite
TEST_DATABASE_URL=sqlite+aiosqlite:///data/test_mewhelp.sqlite
CHECKPOINTER_DB_PATH=data/checkpoints.sqlite
LOCAL_INDEX_PATH=data/local_knowledge.sqlite

CHAT_MODEL=your_chat_model_here
CHAT_BASE_URL=https://your_chat_endpoint_here/v1
CHAT_API_KEY=your_api_key_here

EMBED_MODEL=BAAI/bge-m3
EMBED_BASE_URL=https://api.siliconflow.cn/v1
EMBED_API_KEY=your_api_key_here

RERANK_MODEL=BAAI/bge-reranker-v2-m3
RERANK_BASE_URL=https://api.siliconflow.cn/v1
RERANK_API_KEY=your_api_key_here

MCP_LOGISTICS_URL=http://127.0.0.1:8101/mcp
MCP_AFTERSALES_URL=http://127.0.0.1:8102/mcp

LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_BASE_URL=
LANGSMITH_TRACING=false
LANGCHAIN_TRACING_V2=false
```

local 模式不访问三组模型地址，不需要真实模型密钥。

### 5.2 live 模式必要配置

```dotenv
MEWHELP_MODE=live
CHAT_MODEL=your_chat_model_here
CHAT_BASE_URL=https://your_chat_endpoint_here/v1
CHAT_API_KEY=your_api_key_here
EMBED_API_KEY=your_api_key_here
RERANK_API_KEY=your_api_key_here

DATABASE_URL=mysql+asyncmy://mewhelp:your_password_here@127.0.0.1:3307/mewhelp
TEST_DATABASE_URL=mysql+asyncmy://mewhelp:your_password_here@127.0.0.1:3307/mewhelp_test
MILVUS_URI=http://127.0.0.1:19530
```

要求：

- 聊天模型支持原项目使用的工具调用和结构化输出。
- 嵌入向量维度需要与当前集合的 **1024** 维一致。
- 重排接口使用原项目的 `/rerank` 请求和响应形状。
- 业务库和测试库必须独立。

### 5.3 其余应用配置字段

当前配置类还包含：

- 模型参数：
  - `CHAT_THINKING`
  - `CHAT_REASONING_EFFORT`
  - `CHAT_REASONING_SPLIT`
  - `TOKEN_BUDGET`
- 检索：
  - `RECALL_TOP_K`
  - `RERANK_TOP_K`
  - `SUBQUERY_SPLIT`
  - `RERANK_MIN_SCORE`
  - `EVIDENCE_CONFIDENCE_THRESHOLD`
- 图：
  - `MAX_AGENT_STEPS`
- 意图：
  - `INTENT_MODEL`
  - `INTENT_SMALL_MODEL`
  - `INTENT_MODE`
  - `INTENT_CONF_THRESHOLD`
- 摘要和上下文：
  - `SUMMARY_TRIGGER_MESSAGES`
  - `CONTEXT_WINDOW_TURNS`
  - `CONTEXT_WINDOW_MAX_TOKENS`
  - `SUMMARY_MODEL`
- 工具：
  - `TOOL_DEFAULT_TIMEOUT`
  - `MCP_TOOL_TIMEOUT`
  - `TOOL_MAX_RETRIES`
  - `DEMO_TICKET_DELAY_SECONDS`

其中 `INTENT_SMALL_MODEL`、`INTENT_MODE=cost` 等在源代码中属于配置种子，不能认定已有完整运行时降级实现。

### 5.4 数据库和向量基础设施

目标模板已列：

```dotenv
MYSQL_ROOT_PASSWORD=your_root_password_here
MYSQL_PASSWORD=your_password_here
MYSQL_PORT=3307
MINIO_ROOT_USER=mewhelp_minio
MINIO_ROOT_PASSWORD=your_minio_password_here
```

但 **Compose 尚未改为使用这些变量**。

live 基础设施：

- MySQL。
- Milvus Standalone。
- Milvus 使用的 etcd、MinIO。
- 原检查点仍是独立 SQLite。

当前应用主链路不要求 Redis；Redis 属于可选 Langfuse 栈。

### 5.5 可选 Langfuse

应用接入：

```dotenv
LANGFUSE_PUBLIC_KEY=your_public_key_here
LANGFUSE_SECRET_KEY=your_secret_key_here
LANGFUSE_BASE_URL=http://127.0.0.1:3000
```

自部署还涉及：

- PostgreSQL 数据库连接、账号和密码。
- `SALT`
- `ENCRYPTION_KEY`
- `NEXTAUTH_SECRET`
- `CLICKHOUSE_USER`
- `CLICKHOUSE_PASSWORD`
- `REDIS_AUTH`
- MinIO 账号和密码。
- S3 event/media/batch export 凭据。
- `LANGFUSE_INIT_PROJECT_PUBLIC_KEY`
- `LANGFUSE_INIT_PROJECT_SECRET_KEY`
- `LANGFUSE_INIT_USER_EMAIL`
- `LANGFUSE_INIT_USER_PASSWORD`

独立 `.env.langfuse.example` 尚未创建，需以当前 Compose 为依据整理，不复制教学固定密钥作为生产凭据。

### 5.6 分类器必要数据和模型

实际推理服务要求：

- `data/ch10/onnx/model.onnx`
- `data/ch10/onnx/tokenizer.json`
- `data/ch10/onnx/threshold.json`

训练、评估和导出还要求：

- 训练语料和人工审核结果。
- `data/ch10/dataset/` 下训练、验证、测试集。
- `data/ch10/model/` 下模型和 tokenizer。
- 基座模型 `hfl/chinese-roberta-wwm-ext`。
- 可选 `HF_ENDPOINT`。
- `ml` 依赖组。

这些模型和数据没有随源项目提供，不得从历史报告推断它们存在。

### 5.7 中转诊断凭据

诊断脚本读取：

- `ANTHROPIC_BASE_URL`
- `ANTHROPIC_AUTH_TOKEN` 或 `ANTHROPIC_API_KEY`

这些是当前 AI 工具中转环境，不是目标业务应用必须配置的变量。

不要将其真实值写入项目模板或文档。

## 6. 已知问题

### 6.1 API 与中转问题

后台分析代理曾出现：

```text
503：当前分组下对应模型无可用渠道
```

以及：

```text
400：The requested item was created under a different Azure OpenAI resource.
```

已只读确认：

- 本地中转为 CC Switch，版本 3.20.3。
- 监听 `127.0.0.1:15721`。
- 当前供应商配置为 AgentRouter。
- 转换格式为 `openai_responses`。
- 失败前后的本地供应商 ID 没有变化。
- 本地自动故障转移关闭。
- 代理历史存在 `redacted_thinking` 加密状态。
- 本地记录看不到供应商内部 Azure resource、deployment、endpoint 和具体出站请求体。

因此：

- 不能证明是哪一个 Azure resource 被切换。
- 不能证明唯一根因是 `previous_response_id`。
- 加密状态回放是候选问题，但未被完整验证。
- 新的无旧状态请求返回 401，诊断未通过。
- 没有修改全局中转配置。
- 用户后来明确取消了这部分排查，要求回归迁移目标。

**新会话不要把这次工具中转故障误修到业务代码里。目标项目原模型客户端使用 Chat Completions，不是这条代理 Responses 状态链。**

### 6.2 本机运行环境

已检查：

- macOS，Apple Silicon 环境。
- 有 uv。
- 有 Python 3.12 和 3.13。
- 有现有 MySQL 进程监听 3306。
- 没有 Docker 命令。
- 检查时没有发现 Milvus、应用及 MCP 的对应端口监听。

限制：

- 不允许自行停止现有 MySQL。
- 不允许借用其他项目数据库、密钥或运行产物。
- local 模式应保持隔离。
- live 容器验证目前缺少 Docker 前提。

### 6.3 项目代码和部署遗留问题

1. **默认启动仍未改好**  
   Makefile、`scripts/dev.sh` 仍是源版本，依赖 Docker。

2. **进程停止范围不安全**  
   原 `dev-down` 使用通用 `pkill -f "uvicorn app.main:app"`。新管理脚本旨在替代，但尚未接线或验证。

3. **教学凭据仍存在于旧部署文件**  
   Compose 和 Makefile 尚未完成占位符整理。新 `.env.example` 不代表全部部署文件已安全整理。

4. **两种 MySQL 迁移机制可能重复**  
   Compose 首次自动执行 SQL 与新迁移脚本的记录机制尚未统一。

5. **本地适配器未完成运行验证**  
   不能保证其工具调用、流式块、结构化解析和完整图全部正确。

6. **本地语义能力有限**  
   哈希向量、字词重排、规则意图仅用于无服务流程验证，不代表真实模型能力。

7. **本地退款输出只是工单流程**  
   不代表真实退款资格判断，更不代表支付退款完成。

8. **报告展示需要防止误认**  
   历史报告已隔离，但还需验证缺失报告和模型时页面表现正确。

9. **可选训练任务不一定支持 local 替身**  
   不支持的结构化任务会抛 `NotImplementedError`，需真实模型后运行，不应吞掉错误伪造成功。

10. **独立项目不等于已具备生产安全保证**  
    原项目后台含作业启动和数据管理能力，当前没有完成生产鉴权、权限隔离、TLS、真实业务接入或部署审计。不要用“企业级可上线”掩盖未完成项。

### 6.4 验证范围限制

- `437 passed` 是一轮原测试结果，不是应用实际启动证明。
- 三个 Milvus 集成测试文件被排除。
- 本地模型未被这轮测试验证。
- 新启动管理脚本没有运行。
- `/healthz` 和 `/readyz` 没有实际请求。
- 未执行最终源文件复核。
- 未执行最终全项目敏感信息检查。

## 7. 推荐的继续顺序

1. **先读取当前工作区和本报告。**  
   对照 manifest 确认已有文件，不能重新复制覆盖。

2. **复核源目录未变。**  
   对照 `reference/source-manifest.json` 逐文件计算 SHA-256，只读检查源目录。

3. **确认目标配置和现有运行环境。**  
   检查 `.env` 为 local、数据库位于目标目录、依赖已安装、所需端口是否空闲。不打印密钥。

4. **先验证当前本地适配器。**  
   添加或执行针对本地模型、结构化输出、工具调用、流式块、索引检索和数据库初始化的测试。修复实际失败，不做无关重构。

5. **完成默认启动接线。**  
   修改 Makefile 和 `scripts/dev.sh` 使用项目专属管理入口。保留原评估、RAG 和训练命令，不将章节命名文件一概删除。

6. **启动实际应用和两台 MCP。**  
   新管理脚本的候选命令为：

   ```bash
   uv run --locked python -m scripts.manage run
   ```

   **此命令在当前会话未执行，必须先验证，不能直接写成已确认可用。**

7. **请求健康检查、路由和页面。**  
   验证 `/healthz`、`/readyz`、OpenAPI、聊天页、后台、知识库、审核、观测、主题、分类器验收页面。

8. **跑典型完整链路。**  
   验证订单 1001 物流查询有两个实际工具调用；再验证 RAG 引用、订单选择 interrupt/resume、工单确认和取消。

9. **验证持久化和进程回收。**  
   停止当前项目进程，重新启动，检查业务数据、索引和检查点。不终止其他项目进程。

10. **重新运行最终测试。**  
    明确区分：
    - 可本地运行的测试。
    - 必须真实 Milvus 的集成测试。
    - 必须真实模型的评估。
    - 必须分类器模型的验证。

11. **整理 live 部署配置。**  
    统一 MySQL 迁移、占位凭据、独立 Compose project、端口、MinIO 配置和 Langfuse 配置。

12. **生成 README、MIGRATION 和验证报告。**  
    只写实际执行并验证过的命令。完整记录失败、修复、跳过原因和外部前提。

13. **最终敏感信息和独立性检查。**  
    检查没有真实密钥、源目录写入、其他项目路径依赖或误用历史成绩。

14. **给出分层验收结论。**  
    分别说明：
    - local 是否可运行。
    - 真实模型是否接通。
    - MySQL/Milvus 是否验证。
    - 分类器是否具备模型。
    - 是否具备生产部署条件。

## 8. 给新 AI 的注意事项

- **不要修改、删除或移动源目录中的任何文件。**
- **不要清空目标目录。** 首次目标为空时已经完成复制，现在包含有效成果。
- 不覆盖已有文件；必须先读取，再做最小修改。
- 不从零重写，不再创建另一套客服应用。
- 不删除已完成的代码、数据库、知识索引、测试记录和 manifest。
- 不将本地替身替换成主项目唯一实现，必须保留 live 原接入路径。
- 继续使用占位符密钥，不寻找或复制本机其他项目的密钥。
- 不打印 `.env` 或中转凭据的真实值。
- 不停止、改动或清理现有 3306 MySQL。
- 不使用通用 `pkill` 终止其他应用。
- 保留有效 SQL、测试、评估和训练脚本，即使名称含 `chXX`。
- 保留原作者署名，不因整理迁移删除署名。
- 历史报告只作参考，不能作为目标项目的新验证结果。
- 不把“代码存在”“依赖安装成功”“测试通过”混同于“完整应用运行成功”。
- API 诊断任务后来被用户取消；其产物可以作为参考，但不要让它成为原迁移的前提。
- 本次最后调用了 `/run` skill，但**没有实际执行启动或交互**。
- 本报告基于当前会话已读取的文件、已执行命令、成功的 Edit/Write 结果和返回日志；用户最后要求停止执行，因此没有再运行最终工作区检查。
- **继续前必须先读取当前工作区和本报告，确认是否出现会话外修改，再从未完成项继续。**

## 9. 续接完成状态（2026-10-30，原报告正文保留）

本次已按用户要求接续，而非重新迁移。源目录 295 个文件最终 SHA-256 全部一致，没有写入源目录；现有目标成果保留，并保存了续接前快照。

- local 模式已实际安装并启动主应用及两台 MCP；默认 `make dev`、后台 `make dev-start`、停止 `make dev-down` 已接通和验证。
- 实际 HTTP/SSE 验收通过：订单→物流、售后 MCP、商品库存、RAG 引用、订单选择/中断恢复、工单确认/取消、退款工单及飞轮审核写回。
- 已验证停止/重启、检查点恢复、异常子进程回收；现有 MySQL 3306 未连接或改动。
- 实际 Chromium 浏览器操作聊天、引用和工单取消，11 个后台页面渲染正常，无 JavaScript 错误。
- 最终回归 **469 passed, 5 skipped in 46.03s**；5 个真实 Milvus 用例明确显示跳过原因，可用 `--run-milvus` 显式执行。
- 原 52 块文档保留，验收审核新增 2 条明确标记的非业务知识，当前业务知识与本地向量均为 54 条。
- 已补 README、迁移说明、验证报告、独立 Langfuse 配置模板；Compose 去教学固定凭据、统一 MySQL 迁移入口并本机绑定。
- 密钥继续使用占位符；未继续已取消的 API 中转排查。

本报告第 3～8 节反映续接前状态，不再用于判断当前启动结果。最新入口和外部前提见 [README.md](README.md)，复用/差异与数据保留见 [MIGRATION.md](MIGRATION.md)，实际证据、失败修复与未验证项见 [VERIFICATION.md](VERIFICATION.md)。

**分层结论：local 可运行并已验收；真实模型、MySQL/Milvus/Langfuse 容器和 ONNX 分类器仍未完成真实验证，不宣称生产可上线。**

