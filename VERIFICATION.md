# 实际验证报告

验证日期：2026-10-29 至 2026-10-30。环境：macOS Apple Silicon、Python 3.12.15、uv、目标独立 `.venv`。没有 Docker；未连接用户现有 MySQL 3306。

## 结论

**local 模式已实际安装、启动、驱动核心 HTTP/SSE、操作浏览器，并验证停止/重启与检查点恢复。** 不是仅复制完成或单元测试通过。

最终回归：**469 passed, 5 skipped in 46.03s**。5 个跳过项要求真实 Milvus Standalone，理由在 pytest 输出中明确显示。模型调用的原测试主要使用 mock；新增 local 用例及实际应用请求验证了本地替身，但不能证明真实模型能力。

真实模型、MySQL/Milvus/Langfuse 容器、ONNX 分类器没有完成实际验收，不能称为生产上线版本。

## 1. 安装与修改前基线

| 实际执行 | 结果 | 记录 |
|---|---|---|
| 修改前重跑原测试，显式排除 3 个真实 Milvus 文件 | 437 passed，45.79s | [pytest-resume-baseline.log](log/verification/pytest-resume-baseline.log) |
| `uv sync --locked --python 3.12` | 退出码 0；155 包解析、103 包检查，未改锁文件 | [install-final.log](log/verification/install-final.log) |
| `make init` | SQLite 已初始化；54 块已有文档跳过；0 块补向量、索引仍 54 条 | [init-final.log](log/verification/init-final.log) |

复制和首次安装的前序记录保留，详见交接报告。当前依赖版本：FastAPI 0.139.0、LangChain 1.3.13、LangGraph 1.2.9、MCP 1.28.1、SQLAlchemy 2.0.51。未安装验收可选 ML 组。

## 2. 实际启动与健康

先执行现有 `uv run --locked python -m scripts.manage run`，再修改默认入口。原 local 主链路首轮已能启动；实际物流、RAG、退款中断和工单取消均有响应。

修订后实际执行：

- `make dev-start`：后台启动，等待真实 `/readyz`。
- `make dev-down`：停止本项目及回收子进程。
- `make mcp-up` / `make mcp-down`：独立工具服务发现、起停。
- `make dev`：通过原 Shell 入口启动主应用和 MCP。

记录：[start-resume-original.log](log/verification/start-resume-original.log)、[make-dev-final.log](log/verification/make-dev-final.log)、`log/manager-all.log`。

最新健康响应：

```json
{"ok":true,"mode":"local","real_model":false}
```

最新就绪响应：

```json
{"ok":true,"mode":"local","checks":{"database":true,"knowledge":true,"mcp":true,"graph":true},"real_model_verified":false}
```

主应用在 `127.0.0.1:8000`，物流 MCP 在 8101，售后 MCP 在 8102。3306 上原 mysqld PID 768 保持运行，未连接、终止或修改。

## 3. 核心 HTTP/SSE 验收

执行 `make verify-local`，脚本用真实本地 socket 请求驱动应用，不 mock 图、数据库、模型替身或 MCP。

最终成功记录：[http-local-20261030-000147-52c7ba0a.json](log/verification/http-local-20261030-000147-52c7ba0a.json)，命令输出：[http-local-final-third.log](log/verification/http-local-final-third.log)。共 17 项检查：

| 场景 | 实际检查 |
|---|---|
| 就绪、页面和只读后台接口 | 12 个页面、OpenAPI、静态资源及主要后台 API 正常响应 |
| 分类器缺产物 | 九项区块全部 missing，不将历史报告当当前成功 |
| 订单 1001 物流 | `query_order` 后实际 `query_logistics`；tracking_no 与订单输出一致；工具结果成功 |
| 售后 | 真实 MCP `query_warranty`、`query_return_status`；不误发退款表单 |
| 商品库存 | 原 `query_product` 实际执行，不把静态知识作为库存 |
| 物流 SSE | 工具事件、文本 delta、done、`[DONE]` 齐全 |
| RAG SSE | 证据引用、运费承担条件、文本 delta、done 正常 |
| 四检索策略 | vector、bm25、hybrid、hybrid_rerank 都返回结果 |
| 退款订单选择 | select_order 中断 → resume 1001 → refund_form；确认前无工单 |
| 退款表单 | `create-refund` 仅新增退款类型工单，不执行支付 |
| 工单取消/确认 | 预览前不写；取消新增 0 张；确认新增 1 张 |
| 飞轮 | 唯一验收问题拒答落池 → 原批处理归并 → 待审详情 → 人工填答案通过 → 可检索 |
| 知识预览与会话持久化 | Markdown 切块预览可用，消息已保存 |
| 重启准备 | 新建暂停工单，保存 conversation_id 用于重启恢复 |

人工审核新增知识明确标注“验收数据，非业务政策”。原 52 块知识保留，当前加上 2 条演示审核知识共 54 块，业务表和向量数一致。

## 4. 实际重启与进程回收

使用最终代码执行停止、启动，再通过 `--resume-report` 恢复暂停工单。记录：[http-local-restart-20261030-001759.json](log/verification/http-local-restart-20261030-001759.json)、[http-local-restart-final.log](log/verification/http-local-restart-final.log)。

验证：

- 重启前后知识数相同，正常启动不重复导入。
- 暂停的工单确认从 SQLite checkpointer 恢复；确认后仅新增 1 张。
- 旧物流会话继续问“它的物流到哪了”，使用订单 **1001**，而不是运单号；最新物流工具成功。
- 停止后 8000/8101/8102 释放，原 MySQL 3306 不受影响。
- 模拟仅当前项目物流子进程异常退出，管理器自动停止其余子服务并移除进程记录，然后正常重新启动。

异常回收证据：[process-failure-cleanup.log](log/verification/process-failure-cleanup.log)。没有使用通用 pkill。

## 5. 浏览器交互

使用本机已存在的 Playwright 与隔离 Chromium 上下文，无新增主应用依赖。运行 `scripts/verify_browser.cjs`，实际填写输入、点击发送/新对话/工单取消，不只是获取 HTML。

- 物流：浏览器显示两个工具调用及模拟查询结果。
- RAG：浏览器显示回答、条件和可点击引用。
- 工单：显示预览卡，点击取消后显示本次不建单。
- 11 个后台页面完成浏览器渲染及数据请求；无 JavaScript pageerror/console error。
- 分类器总览显示 0/9、离线和缺产物。

最终结果：[browser-verification.json](log/verification/browser-verification.json)、[browser-final-runtime.log](log/verification/browser-final-runtime.log)。截图已实际查看，确认页面非空、原布局正常：

- [物流聊天截图](log/verification/browser-logistics.png)
- [RAG 引用截图](log/verification/browser-rag.png)
- [工单预览截图](log/verification/browser-ticket-preview.png)
- [分类器缺产物截图](log/verification/browser-acceptance.png)

## 6. 回归测试与跳过

最终命令：

```bash
MEWHELP_MODE=live LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
uv run --locked pytest -q -ra --junitxml=log/verification/pytest-final.xml
```

结果：**469 passed, 5 skipped in 46.03s**。

记录：[pytest-final.log](log/verification/pytest-final.log)、[pytest-final.xml](log/verification/pytest-final.xml)。新增迁移回归共 31 项；原三个被排除文件中不依赖 Milvus 的用例重新纳入。

明确跳过：

- `tests/kb/test_milvus_hybrid.py`：3 个。
- `tests/test_dualwrite.py::test_vectorize_resumes_after_crash`：1 个。
- `tests/test_dualwrite_ch04.py`：1 个。

理由：需要真实 Milvus Standalone :19530，配置后显式 `--run-milvus`。没有用 LocalIndex 冒充真实 Milvus 集成测试。

MySQL 迁移新库、重复运行、无记录已有库拒绝、部分记录跳过的测试使用离线连接替身，只证明控制逻辑，不证明 SQL 在真实 MySQL 上成功。

## 7. 失败与修复记录

没有删除失败日志，以下失败不能被最终成功覆盖：

1. 本地多行证据只取首行：直接协议检查复现；局部修复为完整块解析，并加入流式回归。
2. 多轮指代从所有数字选最后一个，把物流单号误当订单号：改为明确订单标识；重启验收增加最新调用 order_id=1001 与结果成功断言。
3. 售后本地替身一律提出退款：局部适配为原 MCP 查询；真实 live 图保留。
4. 动态商品查询在静态知识闸拒答：`http-local-final.log` 实测失败；只为 local 动态库存/价格接原业务工具，live 不变。
5. 重复验收问题与之前写回的知识相似，无法再证明“零命中落池”：`http-local-final-second.log` 保留失败；改成唯一 ASCII 验收标识，不清库、不删除已有成果。
6. 新演示提示进入 flex body 把聊天布局推偏：首轮截图观察发现；提示移到聊天主栏，复测截图正常。
7. 完整性脚本最初漏掉隔离报告路径中的 `data/`：只调整验证脚本路径，与源报告核对后 15 份指纹一致；未搬动/覆盖报告。

预期拒绝行为：

| 检查 | 实际结果 | 记录 |
|---|---|---|
| 重复启动 | 非零退出，当前服务不受影响 | [duplicate-start-denied.log](log/verification/duplicate-start-denied.log) |
| 未确认知识清空 | 非零退出，无清库 | [reset-denied.log](log/verification/reset-denied.log) |
| 缺 ONNX 文件 | 非零退出，显示三个缺文件，不影响主应用 | [classifier-missing.log](log/verification/classifier-missing.log) |
| 空闲端口下 live 使用模型占位符 | 非零退出，列出待配置项，无真实模型请求 | [live-placeholder-final.log](log/verification/live-placeholder-final.log) |

较早 live 拒绝测试是在服务已运行时被重复启动挡住，不能当占位校验证明；随后停服务，在空闲端口单独复测占位校验通过。

## 8. 配置与完整性

主 Compose 与 Langfuse Compose 已通过 PyYAML 语法、必填变量在模板中存在、宿主端口本机绑定、无固定 container_name 的静态检查。**没有 Docker，未运行 `docker compose config` 或容器，不能以静态检查称部署成功。**

源 manifest 复核 295 个文件 SHA-256 全部一致，无新增、缺失、修改；目标原样复用 224 个、局部差异 30 个、15 份历史报告完整隔离，无未预期丢失。

密钥格式扫描未检出疑似私钥/常见 provider key；三组业务密钥均为占位符。本地数据库、索引及检查点在目标根目录内，运行代码无源目录路径依赖。证据：[integrity-final.json](log/verification/integrity-final.json)。静态扫描不是生产安全审计。

## 9. 未验证或受阻项

- 真实聊天、嵌入、重排：未提供真实凭据；不访问其他项目密钥。
- MySQL/Milvus/Langfuse：无 Docker 或本项目独立服务配置；未触碰现有 3306。
- ONNX：源项目没有模型和训练数据；未下载基座、未训练、未导出。
- 真实模型评估与语料生成：local 不支持其裁判/生成任务，不伪造结果。
- 生产鉴权、权限隔离、TLS、真实业务与支付：仍未完成。

交付时保留本地后台服务运行，访问 <http://127.0.0.1:8000/>；需要停止使用 `make dev-down`。安装、运行与后续 live 配置说明见 [README.md](README.md)。

## 10. 2026-11-18 本机真实基础服务安装

本节更新此前“无 Docker、未验证 MySQL/Milvus”的历史状态。

- Apple Silicon Docker Desktop 4.99.0 安装在 `/Applications/Docker.app`，引擎 29.9.3；4 CPU、8 GB 内存上限、未开启登录自启。数据使用 Docker 标准用户目录。
- `docker compose -p mymewhelp-infra config --quiet` 通过。MySQL 8.4.13 和 Milvus 2.6.22 均为 arm64 镜像，容器 healthy，无 OOM、无重启；端口仅绑定 127.0.0.1。
- 原 MinIO 镜像在 Docker Hub 无法拉取，Quay 备用版本也不可用；采用官方单机脚本的嵌入式 etcd + 本地文件存储配置。未增加第三方镜像源，未启动 Langfuse。
- MySQL 独立业务库 13 张表、9 条迁移记录、6 条 FAQ、2 条种子会话、52 个 pending 文档块；重复初始化和重复建库已验证。独立 `mewhelp_test` 数据库已授权，测试不会清理业务库。
- 真实 MySQL 暴露初始化脚本两处 `%` 被 asyncmy 当参数标记的问题。现有 `test_initialize_is_idempotent` 复现失败后，查询改为绑定参数，种子 SQL 使用 `no_parameters`，复测通过。
- `python -m scripts.smoke_milvus_bm25` 验证 BM25 命中和混合检索通过；正式 knowledge 集合的 dense/sparse 索引已创建，向量数为 0，等待密钥后向量化。
- `.venv/bin/python -m pytest --run-milvus -q --tb=short`：**474 passed，64.27 秒**。完整输出见 [setup-verification-20261118.log](log/setup-verification-20261118.log)。测试使用替身验证模型部分，不代表真实模型质量。
- 测试后容器内存约 MySQL 505 MiB、Milvus 313 MiB；Docker 虚拟机和桌面应用还有额外开销。磁盘实际占用约 2.6 GB（按需增长）。
- `.env` 权限 600，三组 API Key 仍为占位符；旧配置安全备份在 `data/backups/setup-20261118-195618/.env.local`。旧 SQLite 保留，live 检查点单独使用 `data/live/checkpoints.sqlite`。之前的 local 应用进程已停止，当前只运行基础服务。

待完成：手动填写三组 Key，验证 AgentRouter 实际地址、`gpt-6.1-sol` 的工具调用/结构化输出/流式兼容性，执行真实嵌入和重排、完整 live 对话与量化评估。Langfuse、ONNX 训练与真实业务接入仍未完成。

### 同日补充：密钥填写后的最小接口验证

- 三组 Key 已由用户填写；未在聊天或验证日志输出密钥。
- 硅基流动普通版 BAAI/bge-m3：HTTP 200，输出 1024 维；BAAI/bge-reranker-v2-m3：HTTP 200，相关文档排首位。
- 已完成全部 52 个知识块向量化；MySQL vectorize_status 全为 done，Milvus knowledge 查询数量为 52。
- AgentRouter 当前配置的聊天地址返回 HTTP 401、unauthorized_client_error；项目原有 ChatOpenAI 调用也复现。该结果不足以认定密钥本身错误，需核对账号对应接入地址与客户端限制。未启动完整 live 对话、未执行收费模型批量评测。
- 当日官方价格页将上述两个普通版 BGE 模型标为免费；Pro 版单独收费。账户赠金和实际速率限制未读取。

### 同日补充：AgentRouter 双域名和协议排查

用户授权测试 agentrouter.org 与备用 ps.air-outer.com。对两域名分别测试 /v1/models、Chat Completions、Responses、Anthropic Messages，再用标准 OpenAI Python SDK 验证 Chat Completions 与 Responses 流式调用，共 12 项均返回 401 unauthorized_client_error（unauthorized client detected）。未发现可用接入方式，未修改业务聊天地址或模型，也未伪装其他客户端身份。

两个域名的 /api/status 均 200、报告相同版本与主地址；/api/notice 公告仍列 gpt-6.1-sol 可用。因此证据指向客户端准入问题，暂不能确认 Key 本身或后续模型能力。官方文档为 https://ps.air-outer.com/docs/；Codex 指南使用 Responses，Cline 指南使用 /v1 的 OpenAI 兼容协议，均已覆盖测试。先前检索出现的 co.agentrouter.org 文档未用于本次配置或密钥测试。

记录：log/agentrouter-protocol-check-20261118.json。站点使用规范 https://ps.air-outer.com/docs/terms.html 将批量生成训练/微调语料列为不当使用，后续主题分类训练语料生成需另选允许此用途的服务。

## 2026-11-19 百炼千问正式接入与主链路验收

- 用户已配置百炼北京业务空间的 API 地址、Key 和 qwen3.7-flash。前置连通记录见 `log/qwen-connectivity-20261119.json`：普通回答、流式输出、工具调用成功；默认思考模式下结构化意图识别两次缺少 tool_calls，临时传 enable_thinking=false 后通过。
- 已正式增加可选布尔配置 CHAT_ENABLE_THINKING，默认 None 不传；当前 .env 设为 false，通过模型工厂作为 extra_body.enable_thinking=false 发送。原有其他上游思考参数继续保留；密钥和用户填写的模型地址未替换。
- 新增配置默认值、布尔解析、真实 SDK HTTP 请求载荷的回归测试。先确认缺字段和参数未发送时失败，再修复。相关测试 36 项通过；完整 `.venv/bin/python -m pytest --run-milvus -q --tb=short` 为 **479 passed，63.93 秒**，见 `log/qwen-adapter-regression-20261119.log`。
- 已用正式配置验证意图识别返回“物流”、confidence=1.0；无需进程内临时关闭思考。
- 已通过项目管理器后台启动 FastAPI（127.0.0.1:8000）及两个 MCP（8101/8102）；/readyz 数据库、知识库、MCP、图均通过。接口中的 real_model_verified 原为固定 false，未修改该字段语义；本次模型验证以独立测试结果为准。
- 真实 HTTP 测试会话 3：query_order → query_logistics → 最终答复，两个工具均成功，运单号一致；样例耗时 16.96 秒。业务订单、物流仍为项目模拟数据。
- 真实 SSE 测试会话 4：退货运费问题完成混合检索、重排、自评和模型生成，返回 10 条引用及完整 done/[DONE] 事件；样例耗时 27.33 秒。以上两个耗时仅是单次样例，不能作为平均延迟或 P95。
- 完整响应证据见 `log/qwen-live-smoke-20261119.json`。测试只写入标记用户 qwen-smoke-20261119 的验收会话，未创建退款或业务工单。
- 观察到回答包含额外的配送运费/会员权益提示，知识库中不同材料还存在 6 元与 10 元基础运费的冲突；本次仅完成接入与少量链路验证，未进行全量质量评测或调整知识材料/提示词。
- 按用户此前要求，PROGRESS.md 仍已删除；本次没有重建进度文档。当前服务保留运行，后续可用 make dev-down 停止应用和 MCP。


## 2026-11-19 RAG实测审查与核心链路验收

原300题评估已正常结束（01:06:23—01:24:46），跳过记录为0；知识块52。混合重排在240道可回答题上Recall@5=0.984、MRR=0.893、答案要点覆盖度=0.970；同模型离线裁判238/240判忠实。D桶工具充分性检查59/60，D3有标签歧义，不能直接作为网页客服端到端拒答率。

实际HTTP/SSE首轮9场景8通过，库存失败后定位并修复live错误分流，库存/现价复测通过。用户确认基础运费为6元，原地更新知识块5/14并重嵌，pending=0、总数52，检索和回答复测通过。A5/E41标准金额随业务口径更新，原报告与题集另存档，不改变意图/拒答标签。

积分兑换自动包邮的模型错误在真实接口复现；两轮提示词尝试没有稳定解决，已全部撤回，不能标为修复成功。最终完整回归：495 passed in 63.63s (0:01:03)。

详见[评估审查报告](log/verification/RAG_REVIEW_20261119.md)，其中包含全部测量口径、原始证据路径及已知限制。未重跑新版300题，未完成正式性能/成本采样或主题分类微调。


## 2026-11-19 知识闸门、人工复检材料与长对话专项评测

新增评测脚本与7项计数/采样/表达正反例测试，不修改客服业务逻辑、阈值或题目标签。300题真实retrieve_knowledge节点重放完成，0技术失败：分数闸误放4/60、误拦14/240；加自评后误放2/60（3.33%）、误拦25/240（10.42%）。D3有歧义，单列剔除对照1/59，不替换主表。

10组40轮合成历史回放，真实写MySQL并生成40次滚动摘要；80个事实检查经表达规范化后，摘要保留与最终回忆均78/80（97.5%），相同近期原文不带摘要为0/80。不是400轮完整HTTP交互，不冒充真实用户总体表现；初版严格匹配分数和全部模型回答保留，规范化计分没有重跑模型。

人工材料为24个固定随机题（23份已生成回答、1题被拦）加2个单列定向题。截至本次交付没有收到实际人工判断，人工幻觉率为null，不能写0%。

最终工程回归：502 passed in 60.95s。完整结果和测量范围见[data/evaluations/quality-20261119-v1/REPORT.md](data/evaluations/quality-20261119-v1/REPORT.md)，原始文件与代码/资料校验值一并保存。


## 2026-11-19 随机样本人工复检完成

用户逐批实际审核23条已生成的随机样本回答，最终21条有据、2条含无据事实（R02遗漏偏远地区满额免基础运费条件；R24将通电时长建议说成确定限制），抽样幻觉率2/23=8.70%。最初分层随机24题，1题被闸门拦截，没有回答，未计入已作答幻觉率分母；两道定向回归题另列。R01初判经用户复核改为有据，原话与复核事件均保留。此为单名用户对当前样本的人工判断，不是全量或生产总体幻觉率。记录见data/evaluations/quality-20261119-v1/human_review_final_summary.json。


## 2026-11-19 本机性能与聊天模型用量采样

临时ASGI观测包装复用原业务应用，通过127.0.0.1:18080进行30个正式HTTP/SSE样本（6类各5、单并发、新会话），另有6预热和1探针。正式样本响应完整及路径检查30/30，不等于答案正确率100%。正式样本完整响应均值15.15秒、首段文字均值14.55秒，最大30.74秒；各类样本不足以宣称生产P95/QPS。

正式样本125次逻辑聊天模型调用，输入136147（缓存读取64512）Token、输出5656 Token，用量覆盖完整。按当日官方公开价估算千问聊天部分为0.02143228元；含全部预热和探针37个观测请求为0.02657012元。不是实际账单，不含嵌入/重排等费用。

工程回归507 passed in 73.85s。临时观测进程已退出，原8000项目就绪检查正常；业务代码、.env、Docker配置未改。报告见[data/evaluations/performance-20261119-v1/REPORT.md](data/evaluations/performance-20261119-v1/REPORT.md)，同时保存简历表述建议、全部原始事件、用量、价格及源码快照。


## 2026-11-19 无历史指代补全优化及主题分类准备

仅在coref.resolve空历史时提前返回原句，保留历史/摘要模型处理。6项新增测试经历红绿验证；相关44项通过，完整Milvus回归513 passed in 71.88s。真实两轮HTTP验证首轮指代模型0次、追问1次，订单1001物流成功。相同30首轮固定样本中逻辑模型调用125→95，减少24%；其他节点计数相同，完整响应均值15.15→12.21秒，仅作为先后采样观测，不宣称稳定提速或生产SLA。临时18080进程已停，8000就绪检查正常。详见data/evaluations/coref-optimization-20261119-v1/REPORT.md。

主题分类已安装ml可选依赖，torch/transformers/onnxruntime可导入，MPS可用；现有预标注器黄金样例30/30通过。17主题每类2条、共34条模拟预览已生成，未人工审核、未用于训练；已发现多标/错标，不能直接作为金标。本轮没有启动正式语料构建、分类模型训练或ONNX服务，黄金样例通过率不代表训练模型准确率。


## 2026-11-20 RoBERTa主题分类实训与ONNX部署

用户确认到货质量问题要求换新归质量问题＋退换货。1535条去重语料经模型复标一致性筛选保留916条（演示池3、模拟913），隔离619条，不冒充人工金标。近似复制阈值0.9从训练侧移除8条；固定训练1478（含增强）/验证92/测试92，训练前后SHA256一致。MPS训练8轮520.8秒，恢复第6轮最佳权重。验证集九阈值选0.30，固定测试集上同权重默认0.5的micro-F1为88.79%，定标后93.12%（+4.32个百分点）；macro-F1为87.17%，整句标签全对77/92。商品信息/保修维修未过预设红线，其他仅1条且漏标。

ONNX全92条数值容差及实际标签校验通过，8110服务全92条预测也与评测一致；验证集ONNX九阈值重放仍选0.30。50次本机单条HTTP单并发平均15.84ms，非生产SLA。模型390.39MiB，采样服务RSS约720MiB，大批次验证后约828MiB，未做量化压缩。14条演示池问题完成归类，第二次新增0；8000和8110就绪正常。代码完整回归518 passed in 64.26s。报告、简历口径、源码、数据指纹和实际标签计数见data/evaluations/topic-training-20261120-v1/。
