# 迁移记录

## 目的与边界

接续已经迁移到一半的 MyMewHelp，保留现有代码、数据、索引与测试成果，补齐独立启动和实际验收。不重新复制项目，不从零编写另一套客服系统。

- 源目录：`/Users/kaii/MyProjects/MewHelp/MEWHELP python`，仅只读检查。
- 目标目录：当前 MyMewHelp。
- 首次交接依据：[MIGRATION_HANDOFF.md](MIGRATION_HANDOFF.md)。
- 接续时间：2026-10-29 至 2026-10-30。
- 两边没有可用 Git 仓库；未执行 Git 初始化、提交或回滚。
- 保留原作者 @小林coding 署名。

## 接续前已有成果

前序已复制主应用、MCP、SQL、测试、六份知识材料、锁定依赖与有效脚本；创建 local 适配器及配置、SQLite 兼容模型、初始化脚本、健康检查、进程管理脚本。已有业务数据库与 52 条本地知识向量。

本次首先核对交接报告，并在修改前重跑原可运行基线：437 个测试通过，45.79 秒。那轮显式排除三个真实 Milvus 集成文件，不能视为应用已启动。

已有成果快照保存在 [reference/resume-baseline-20261029-111737/](reference/resume-baseline-20261029-111737/)。包含待修改代码、脚本、SQL、测试、配置模板、锁文件和 SQLite 数据库副本；不复制真实密钥，原 `.env` 保留。未清空目标，未重写已有交接报告。

## 复用与排除

### 保留并复用

- FastAPI `app.main:app`；原聊天和全部后台页面。
- `/api/chat` SSE、`/api/agent`、actions、会话、反馈、知识录入、审核和后台作业接口。
- 原 LangGraph 编排、消息与检查点、中断续跑、置信度兜底。
- 原注册中心、工具执行引擎、业务模拟数据，以及物流/售后两台真实 MCP 进程。
- RAG 切块、双写、检索、重排、引用、数据飞轮和 SQL 种子。
- 原评估及 `scripts/ch10/` 训练/推理脚本；章节命名不作为删除理由。
- 原 live 模型客户端与 Milvus、MySQL、Langfuse 接入路径。

### 沿用前序排除，不重新删除文件

教学设计文档、手写 Agent 实验、临时图实验、工具扩展示例及 `.DS_Store` 不参与目标运行；模板和说明由目标文档替代。完整初始排除列表见 [reference/source-manifest.json](reference/source-manifest.json)。

15 份源历史报告保存在 [reference/source-reports/data/](reference/source-reports/data/)，保留原始内容和指纹，但不放入活动 `data/chXX/reports/`。后台的 missing 状态是当前事实，不把历史成绩当本次成功。

API 中转诊断脚本保留为非运行依赖，本次没有继续该已取消任务，也未改动全局中转配置。

## 本次局部改动

### 启动与进程管理

- `Makefile`、`scripts/dev.sh` 接到已有 `scripts.manage`，默认启动不再强制 Docker/Colima，也不 `source .env`。
- 增加 `make init`、`dev-start`、`dev-down`、`verify-local`、独立基础设施和迁移入口；原知识、评估、训练命令保留。
- 管理器后台启动等待真实 `/readyz`；独立 MCP 组验证工具发现，不仅看端口。
- 启动参数标记项目根目录，停止核对当前项目；失败、超时和子服务异常退出回收自己的进程。
- 未使用通用 pkill；端口冲突与重复启动明确失败，不停止其他项目。
- 分类器缺模型时预先报错，不阻塞主应用，也不先安装缺模型任务的 ML 依赖。
- 新建确认式 `scripts/reset_kb.py`，清空知识必须显式 `CONFIRM=YES`；本次只验证未确认拒绝，没有清库。

### 本地适配器与链路

首轮实际启动已证明原本地模型可以驱动图、结构化输出、工具和 SSE，没有重写其主实现。补充实测后修复：

1. 多行知识证据只取首行：保留完整证据块，避免丢失条件与规则。
2. 多轮指代把物流单号误作订单号：仅匹配明确“订单/订单号/order_id”上下文。
3. 本地售后查询错误展示退款选项：调用已有 `query_warranty`、`query_return_status`，不声称退款资格。
4. 本地动态商品查询被知识闸拦下：只在 local 且查询库存/价格时走原 `query_product`；live 路由不变。
5. 日志、后台知识摘要与页面增加 local 标识，不把 SQLite 或字词检索称为真实 Milvus/语义能力通过。

原图依旧把“售后”接到退款政策子流程；本次没有对 live 业务设计做无关重构。本地特定售后查询只是流程替身，真实业务上线仍需重新验收。

### 数据库与部署配置

- 主 Compose 改为本项目环境变量、独立 project、本机端口、MySQL 3307；MinIO/Milvus 共用同一套凭据。
- 移除 Compose 自动 SQL 初始化挂载，只有 `scripts.init_db --migrate` 执行 SQL 并记账。
- 已有表但无迁移记录时拒绝盲目重复 ALTER，保留数据，由操作者先备份核对或使用独立新空库。
- Langfuse 使用独立 `.env.langfuse.example` 与 `LF_DATABASE_URL`/LF MinIO 凭据，去除教学固定密码和 key；Redis 健康检查带认证，宿主端口仅本机绑定。
- 本机无 Docker，Compose 仅完成 YAML、模板变量及端口一致性的静态检查。真实容器和 MySQL 非事务性 DDL 没有验收。

### 验证与文档

- 新增 `tests/test_local_migration.py`，覆盖本地协议、工具流、检索持久化、初始化幂等、配置路径、管理器、迁移控制及 live 行为保留。
- 5 个真实 Milvus 用例改为显式 `--run-milvus`；原三个文件中不需 Milvus 的数据库用例重新纳入默认测试。
- 新增实际 HTTP/SSE、浏览器与只读完整性验收脚本，不替代原应用。
- 新增 [README.md](README.md)、[VERIFICATION.md](VERIFICATION.md)；交接报告末尾追加续接结论，原文保留。

## 数据保留与运行产物

原 52 条文档及向量未删除、未重建。验收新增 2 条带“验收数据，非业务政策”的人工审核知识，现在业务知识与向量均 54 条，pending 为零。另有验收会话、工单、工具审计与飞轮条目；它们是验证轨迹，不是生产业务或训练成绩。

正常启动/初始化重复执行没有重复导入原文档；运行数据、进程记录与日志不要求纳入版本控制。此前及本次所有测试/失败记录均保留在 `log/verification/`。

## 最终完整性

依据原 manifest 复核：源目录 **295 个文件 SHA-256 全部一致**，无新增、缺失或变化。

目标与源文件对照：224 个原样复用、30 个有目标差异（包含前序改动、替代模板及目标 README）、15 份历史报告完整隔离。没有未预期缺失；完整路径与指纹核验结果见 [log/verification/integrity-final.json](log/verification/integrity-final.json)。新增迁移文件不属于原 manifest 计数。

三组业务模型密钥仍为占位符；格式扫描未检出疑似私钥或常见 provider key。不读取、使用或复制其他项目密钥。目标运行源码没有源目录路径依赖，本地数据路径均在目标内。静态扫描不是完整安全审计。

## 分层交付结论

| 层级 | 状态 |
|---|---|
| local 安装、启动、核心 HTTP/SSE、浏览器与重启 | 已实际验证 |
| 原 live 客户端 mock 回归 | 已通过，不代表真实上游接通 |
| 真实聊天/嵌入/重排 | 未配置，未验证 |
| MySQL/Milvus/Langfuse | 已整理配置；无 Docker，未实际验证 |
| ONNX 分类器与训练流水线 | 源未提供模型/语料，missing；未训练、不伪造 |
| 生产上线条件 | 未完成鉴权、权限隔离、TLS、真实业务和支付接入 |

local 迁移可交付；真实服务接入与生产验收仍需补充外部前提。实际命令、证据和失败修复过程见 [VERIFICATION.md](VERIFICATION.md)。
