# 🧠 Task Planner — 智能任务规划引擎

[![Python 3.14+](https://img.shields.io/badge/python-3.14+-blue.svg)](https://www.python.org/downloads/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
![Tests: 213 passed](https://img.shields.io/badge/tests-213%20passed-green.svg)
[![Pydantic v2](https://img.shields.io/badge/pydantic-v2-E92063.svg)](https://docs.pydantic.dev/)
![Async](https://img.shields.io/badge/async-ready-green.svg)

> 基于 **LangGraph** 与 **大语言模型** 的自主任务规划引擎，支持动态 DAG 编排、多模态意图识别与全流程可观测性评估。
> **UI / 任务 / LLM / DB 全异步**（FastAPI backend + uvicorn 持久 loop + Motor + AsyncOpenAI）。

______________________________________________________________________

## 🎯 项目定位

**个人学习研究项目**，目标是"无限逼近生产可用、但不保证生产环境不崩"。重试 / 熔断 / 限流 / 健康检查等增强已具备雏形，但缺少多 worker 验证、鉴权、SLA 与容量规划。**请勿直接用于生产**，上线前需自行补齐认证、持久化任务队列与监控告警。

______________________________________________________________________

## ✨ 核心特性

**规划与执行**

- 🧠 **智能意图识别** — LLM 精准理解需求，自动判断是否需要规划
- 📊 **动态 DAG 生成** — 复杂任务拆解为原子节点，自动构建依赖关系图
- 🔄 **流式执行与实时反馈** — FastAPI 持久 loop 驱动流式推送，前端轮询更新流程图
- ✅ **节点级人工确认** — 支持标记完成 / 跳过 / 失败，精细控制执行流程
- 📜 **完整历史追溯** — 任务持久化，支持断点续传、重新规划
- 🧪 **评估套件** — 内置 Crucible 评估引擎，支持 HITL 人工审查

**可视化与导出**

- 🎨 **交互式可视化** — Dash + Cytoscape 流程图交互，节点状态清晰
- 📤 **多格式导出** — SVG / PNG / PDF / DOT / HTML / JSON

**架构与工程**

- 🔌 **全链路异步** — UI 回调 / 后台任务 / LLM / DB 统一跑在 uvicorn 持久 loop（FastAPI backend + Motor + AsyncOpenAI），无一次性 loop 陷阱；Dash 4.2+ 原生异步回调，无需独立后台 loop
- ⚙️ **配置系统** — `cog` 包，scope 分级 + 密钥 `from_env` 强制；自动从 `cog.snapshot()` 生成表单
- ⚙️ **无缝配置抽屉** — 主应用右下角悬浮入口（URL 驱动路由），支持热重载；另保留 `task-planner-config` 独立 CLI 降级路径（端口 8051）
- 🧱 **Pydantic 值对象** — `IntentModel` / `NodeExecResult`，边界校验 + IDE 补全
- 🛡 **违禁词库** — AC 自动机 + 白名单子串豁免 + block/review 分级
- 📦 **可选依赖全走优雅降级** — `pyahocorasick` / `ruamel.yaml` / `orjson` / `psutil`

**质量与护栏**

- 🛡 **类生产级增强**（非生产承诺）— 重试、熔断、限流、健康检查、结构化日志；缺多 worker 验证与鉴权
- 🧪 **测试护栏** — 213 单元测试 + 57 集成 / 评估测试（含 MongoDB + Redis）+ 全绿 CI（红黄线分离）

______________________________________________________________________

## 🏗️ 架构概览

```text
┌──────────────────────────────────────────────────────────┐
│  Dash UI（新建任务 / 历史记录 / 节点操作）              │
└──────────────────────────┬───────────────────────────────┘
                           │ 轮询 (Interval 1000ms)
┌──────────────────────────▼───────────────────────────────┐
│  Stream Manager                                           │
│  submit() → uvicorn 持久 loop                            │
│  TaskStreamState → 前端轮询                               │
└──────────────────────────┬───────────────────────────────┘
                           │
┌──────────────────────────▼────────────────────────────────┐
│  Agent（LangGraph 驱动）                                 │
│  intent → plan → refine → save → render → execute         │
│  （节点 async；执行在 uvicorn loop 上，支持 cancel_event）│
└──────┬───────────────────────────────┬───────────────────┘
       │                               │
┌──────▼─────────────┐       ┌─────────▼──────────────────┐
│  LLM Client        │       │  Database                   │
│  AsyncOpenAI       │       │  MongoDB (Motor 异步)        │
│  （按 loop 缓存 +  │       │  （异步——见下"关于异步边界"）│
│   Semaphore 限流）  │       └─────────────────────────────┘
└────────────────────┘
       │
┌──────▼───────────────────────────────────────────────────┐
│  取消机制（双通道）                                        │
│  ① cancel_event（asyncio.Event，协作式）                  │
│  ② register_abort（_aborts 注册表，硬取消 worker 协程）   │
│  → 等待 LLM 响应时不再"最长等 60s"，见「关键机制」       │
└───────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────┐
│  会话存储层（可插拔，SessionStore Protocol）               │
│  InMemorySessionStore（默认） / RedisSessionStore（可选） │
└───────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────┐
│  旁路（可选，独立进程）：                      │
│  ┌────────────────────────┐                   │
│  │  config_ui（端口 8051）│                   │
│  │  只读写 config/*.yaml  │                   │
│  │  和 .env，不连 DB/LLM  │                   │
│  └────────────────────────┘                   │
└───────────────────────────────────────────────┘
```

### 关于异步边界（当前方案）

2026-11-23 ~ 11-25 迁移至 Dash + FastAPI backend（`dash[async,fastapi]`），由 uvicorn 提供持久 event loop。回调本身为 async，直接 `await` 或 `asyncio.create_task` 即可跨回调存活；**当前 UI 回调 / 后台任务 / LLM / DB 四层全异步**。

| 层 | 选型 | 理由 |
|---|---|---|
| UI 回调 | async（FastAPI backend） | uvicorn 持久 loop |
| 后台任务 | 直接 `asyncio.create_task` | 同一 loop 内跨回调存活 |
| DB 客户端 | Motor 异步 | 绑定 uvicorn loop，连接池复用 |
| LLM 客户端 | `AsyncOpenAI`（按 loop 缓存 + Semaphore） | 真异步调用；shutdown 时 `await aclose_llm_client()` 关闭连接池 |

**数据库**：从同步 pymongo 切换为异步 `motor>=3.6.0`，`AsyncIOMotorClient` 在首次 await 时绑定到 uvicorn 的 loop，之后跨回调复用，连接池正常；pymongo 作为底层依赖保留。

**LLM 客户端**（`infrastructure/llm/client.py`）：异步懒加载单例，按 event loop 缓存。`get_llm_client()` 首次 `await` 时创建 `AsyncOpenAI` 与自定义 `httpx.AsyncClient`（超时 + 连接池上限），同 loop 内复用，检测到 loop 变化时重建并记 warning。`get_semaphore()` 返回绑定当前 loop 的 `asyncio.Semaphore(LLM_MAX_CONCURRENT)`，是 LLM 并发的实际上限。`aclose_llm_client()` 已挂在 `app.py` 的 FastAPI shutdown 事件中 `await`，进程退出时关闭连接池。`AsyncOpenAI` / `asyncio.Lock` / `asyncio.Semaphore` 仍绑 loop，故客户端层保留「按 loop 缓存」作防御，见 `client.py` 模块 docstring。

**依赖变更**：`pyproject.toml` 中 motor 提升为主依赖，`db_extra` 组清空；新增 `uvicorn[standard]>=0.30.0`；dash 依赖改为 `dash[async,fastapi]>=4.4.0`。

**会话存储**：可插拔，由 `SessionStore Protocol` 约束，默认 `InMemorySessionStore`，可选 `RedisSessionStore`。

### 状态契约：多角色协作的黑板通信模型

```text
TaskState:
  ├── question: str
  ├── tenant_id: str
  ├── plan: Plan                          ← plan 节点写入
  ├── node_results: dict[str, NodeResult] ← execute 节点写入
  ├── intent: IntentModel                 ← intent 节点写入（Pydantic 值对象）
  └── stream_state: TaskStreamState       ← Stream Manager 维护
```

每个节点函数有清晰的输入 / 输出契约，由 `core/graph/schemas.py` 中的 Pydantic 模型约束。

### 关键机制（2026-11-25、26 加固）

**① 双通道取消**

覆盖"等待 LLM 响应中"与"节点间流转中"两种窗口，任一通道触发即终止本次执行。

| 通道 | 作用对象 | 机制 |
|---|---|---|
| `cancel_event`（`utils/context.py`） | async 节点、LangGraph 流式循环 | 节点在 await 点轮询 `cancel_event.is_set()`，主动退出 |
| `register_abort`（`services/agent/commands.py`） | worker 协程与正在 `await` 的 LLM 调用 | `_aborts` 注册表硬取消 task（pop 调用）后再置 `cancel_event`；`launcher` 的 finally 负责注销 |

**② `start_stream` 重复启动防护**

同一 `task_id` 重复点击"开始执行"曾会拉起第二个 runner，两个 loop 并发写同一 `TaskStreamState`，导致前端流程图跳变。2026-11-26 的边界防御让 `start_stream` 对重复启动直接 `raise RuntimeError`，不再新建 runner。

**③ `resume_stream` 的覆盖清理**

从历史记录"继续执行"时，若该任务已有残留 runner（上次中断未清理），先 cancel + 等待其退出，再启动新 runner；不做清理会出现旧 runner 复活并覆盖新状态。

**④ `_resume_locks` 只增不减的修复**

`services/stream/cleaner.py` 的 `_resume_locks` 是 `dict[task_id, asyncio.Lock]`，原实现只写入不删除，长会话下无界增长（内存泄漏）。现在在 stream 状态清理时同步 `pop` 对应锁，字典规模随活跃任务数收敛。

______________________________________________________________________

## 🚀 快速开始

### 环境要求

- **Python 3.14+**（`StrEnum` / `NotRequired` / PEP 649 / PEP 695 原生）
- **MongoDB**（本地或远程）
- **LLM API Key**（OpenAI 兼容接口，如 DashScope）

### 依赖项

- `motor>=3.6.0`（异步 MongoDB 驱动，适配 FastAPI backend 持久 loop）；pymongo 作为底层依赖保留
- 可选加速：`orjson`、`pyahocorasick`、`ruamel.yaml`、`psutil`
- 运行时：`uvicorn[standard]>=0.30.0`；Dash：`dash[async,fastapi]>=4.4.0`

### 1. 安装

```bash
git clone https://github.com/Duckherewegoo/task-planner.git task-planner
cd ./task-planner

# 核心依赖
pip install -e .

# 可选加速 + 开发依赖
pip install -e ".[orjson,dev]"
```

### 2. 起 MongoDB

**方式 A：Docker（推荐）**

```bash
docker run -d --name task_mongodb -p 27017:27017 mongo:7.0
```

**方式 B：本地 mongod**

```bash
sudo systemctl start mongod
```

**完整使用流程**

```bash
# ── 开发模式（只 mongodb）──
docker compose up -d
task-planner                        # 主应用在宿主机跑

# ── 生产模式（全容器）──
export DASHSCOPE_API_KEY=sk-xxx
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d

# ── 生产 + 配置工具 ──
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
    --profile config up -d

# ── 看日志 ──
docker compose logs -f app

# ── 停 ──
docker compose down                 # 停服务，保留数据卷
docker compose down -v              # 停服务 + 删数据卷（危险）
```

### 3. 配置 `.env`

在项目根目录创建 `.env`（参考 `.env.example`）：

```bash
# ── LLM（密钥类字段：必须从环境变量读，禁止落盘到 YAML）──
DASHSCOPE_API_KEY=your_api_key
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
USE_MOCK_LLM=false              # 开发调试可设 true，跳过真实调用

# ── MongoDB ──
MONGO_HOST=localhost            # Docker Compose 网络里可用 "task_mongodb"
MONGO_PORT=27017
MONGO_DB=task_planner_db       # 集成测试库名须以 _test 结尾，否则跳过

# ── 日志 ──
DEBUG=false                     # 默认 false（生产安全）；调试时设 true
LOG_CONSOLE_LEVEL=INFO

# ── Checkpointer ──
CHECKPOINTER_TYPE=memory        # memory / sqlite / postgres

# ── 说明 ──
# 其他普通配置（超时、并发、端口等）请改 config/schema.yaml。
# 用户级偏好（主题、UI 端口）请改 config/user.yaml，见该文件内注释。
```

### 4. 启动

```bash
# 方式 A：pip 安装的入口
task-planner

# 方式 B：模块运行
python -m task_planner.main.app
```

启动入口是 `src/task_planner/main/app.py`（FastAPI backend + uvicorn，等价于 `uvicorn task_planner.main.app:server`）。浏览器访问 <http://localhost:8050>。

______________________________________________________________________

## ⚙️ 配置说明

### 读取顺序与密钥规则

```text
环境变量（仅 from_env=true 的字段，如密钥）
        ↓ 覆盖
config/user.yaml（仅 scope=user 的字段）
        ↓ 覆盖
config/schema.yaml（默认值）
```

**密钥类字段（如 `DASHSCOPE_API_KEY`）永远不落盘**，只从环境变量读——`schema.yaml` 里以 `from_env: true` 声明，运行时经 `ConfigEntry` 护栏校验。完整配置声明见 `config/schema.yaml`；配置中枢代码见 `src/task_planner/infrastructure/cog/`。

### 配置项

| 变量 | 说明 | 默认值 / 备注 |
|---|---|---|
| `DASHSCOPE_API_KEY` | LLM API Key | 必填 |
| `DASHSCOPE_BASE_URL` | API Base URL | DashScope 兼容模式 |
| `USE_MOCK_LLM` | 跳过真实 LLM 调用（开发 / 评估） | `false` |
| `MONGO_HOST` | MongoDB 主机 | `localhost`（宿主机跑应用时）；Docker 网络内用 `task_mongodb` |
| `MONGO_PORT` | MongoDB 端口 | `27017` |
| `MONGO_DB` | 数据库名 | `task_planner_db`（`*_test` 结尾才跑集成测试） |
| `DEBUG` | 调试模式 | `false` |
| `LOG_CONSOLE_LEVEL` | 控制台日志级别 | `INFO`（`DEBUG=true` 时为 `DEBUG`） |
| `CHECKPOINTER_TYPE` | LangGraph checkpoint 后端 | `memory` |
| `CHECKPOINT_DB_PATH` | SQLite 路径（type=sqlite 时） | `checkpoints.db` |
| `LLM_MAX_CONCURRENT` | 最大并发 LLM 请求 | `10` |
| `LLM_TIMEOUT` | LLM 请求超时（秒） | `120` |
| `LLM_MAX_RETRIES` | 重试次数 | `3` |
| `LLM_NODE_TIMEOUT` | 单节点执行超时（秒） | `60` |
| `DASH_HOST` | Dash 监听地址 | `0.0.0.0` |
| `DASH_PORT` | Dash 监听端口 | `8050` |

### 修改配置的方式

按身份选择：

| 身份 | 方式 | 影响范围 |
|---|---|---|
| 用户 | 主应用配置抽屉，或启动 `task-planner-config` 改字段后保存 | 只影响 `config/user.yaml` 和 `.env` |
| 用户 | 编辑 `config/user.yaml` | 仅 `scope=user` 的字段生效（防越权） |
| 开发者 | 编辑 `config/schema.yaml` | 声明值 + purpose + scope + type，新增字段自动出现在配置工具 |
| 运维 | 环境变量 | 密钥类字段（`from_env=true`）只能从环境变量读 |

**图形化（日常推荐）**：在主应用（端口 8050）点击右下角 **⚙️ 悬浮按钮**，无缝滑出配置抽屉，修改后点击保存即可，支持 `user.yaml` 和 `.env` 热重载。

**独立工具（降级 / 运维）**：主应用挂了，或需要单独一个干净的配置面板时，运行 `task-planner-config`，浏览器访问 <http://127.0.0.1:8051>。

- 自动从 `cog.hub.snapshot()` 生成表单（新增字段无需改工具代码）
- 普通配置写 `user.yaml`，密钥写 `.env`
- 可点「重新加载」从磁盘重读（内部调用 `hub.reload()`）
- 保存后主应用需重启生效：两个进程各持有自己的 hub 实例，通过文件系统间接通信
- 与主应用完全隔离：不 import 主应用、不连 DB、不连 LLM

端口覆盖：

```bash
CONFIG_UI_HOST=127.0.0.1
CONFIG_UI_PORT=8051
```

**手改**：`config/user.yaml`（普通配置）+ `.env`（密钥）。

**代码引用**：

```python
from task_planner.infrastructure.cog import hub
# hub.user.THEME / hub.dev.LLM_TIMEOUT
```

______________________________________________________________________

## 🎮 使用示例

### 1. 新建任务

输入示例：

> "教我做甜口西红柿炒鸡蛋，需要详细步骤"

点击 **🚀 开始规划**，系统会：

1. 识别意图（是否需要规划）
1. 生成 DAG（节点 + 依赖边）
1. 细化每个节点的操作细节（如启用）
1. 渲染交互式流程图

### 2. 节点操作

- 点击流程图节点 → 右侧显示前置条件、操作细节、后置条件
- **▶️ 开始执行** 运行根节点，执行完成后进入 interrupt 等待用户确认
- **✅ 完成 / ⏭️ 跳过 / ❌ 失败** 单节点操作
- 系统自动解锁下游（`done` 解锁 hard 依赖，`failed` 仅解锁 soft 边）

### 3. 历史记录

- **继续执行**：从中断点恢复
- **重新规划**：基于原始需求重新生成
- **修改规划**：微调后重新规划
- **重试失败节点**：自动重试失败节点
- **批量删除**：清除历史数据

### 4. 数据导出

- 图像：PNG / SVG
- 数据：JSON / DOT / HTML（自包含交互式流程图）

______________________________________________________________________

## 📁 项目结构

```text
task_planner/
├── CHANGELOG.md                       # per-module 变更历史（源文件顶部只留最近一条 + 指针）
├── config/                            # 🔴 配置数据（外部，可挂载）
│   ├── schema.yaml                    # 开发者声明：value / purpose / scope / secret / from_env
│   └── user.yaml                      # 用户覆盖（仅 scope=user 生效，不入库）
├── data/                              # 🔴 数据（外部，可挂载）
│   ├── blocked_words/                 # 违禁词库，17 个 txt，扁平存放
│   │   ├── xx词库.txt               # → tier=block
│   │   ├── xx词库.txt               # → tier=block
│   │   ├── 涉枪涉爆.txt               # → tier=block
│   │   ├── xx词库.txt               # → tier=block
│   │   ├── COxx词库.txt           # → tier=review
│   │   ├── Gxx补充词库.txt            # → tier=review
│   │   ├── …（其余 11 个：广告类型等）
│   └── whitelist.txt                  # 白名单：子串豁免，命中则不拦
├── docker-compose.yml                 # 仅 mongodb（开发模式）
├── docker-compose.prod.yml            # 全容器（生产模式，含 config profile）
├── Dockerfile                         # 应用镜像
├── docs/
│   ├── adr/                           # 架构决策记录（0000 为索引）
│   │   ├── 0000-index.md
│   │   ├── 0001-async-boundary.md     # ⚠️ Superseded by 0009
│   │   ├── 0002-full-chain-async.md   # ⚠️ Superseded by 0001
│   │   ├── 0003-gradio-to-dash.md
│   │   ├── 0004-langgraph.md
│   │   ├── 0005-mongodb.md
│   │   ├── 0006-cog-config.md
│   │   ├── 0007-python-314.md
│   │   ├── 0008-small-decisions-log.md
│   │   └── 0009-fastapi-async-boundary.md   # ✅ 当前异步边界决策
│   ├── ARCH_FUTURE.md                 # 未来探索方向（非生产承诺）
│   ├── DESIGN_task_context_v1.md      # 设计演进留痕
│   └── DESIGN_task_context_v2.md      # 当前：TaskSession / TaskStreamState 双轨
├── examples/
│   └── config_hub_usage_example.py    # cog 用法示例
├── scripts/                           # 运维与一次性迁移脚本
│   ├── audit_private_imports.py       # 私用导入审计
│   ├── bye_bye_cancle_config.sh
│   ├── changelog_migrate.py           # Changelog 集中迁移（一次性）
│   ├── check_bad_words_len.py         # 违禁词长度分布诊断
│   ├── check_config_drift.py          # 配置漂移检测（全量）
│   ├── simple_check_config_drift.py   # 配置漂移检测（简化版）
│   ├── dev_up.sh
│   ├── find_cyto_configs.py           # Cytoscape 配置搜索
│   ├── make_future_be_now.py
│   ├── migrate_config_imports.py      # 旧 config 引用迁移
│   ├── remove_compat_shells.py
│   └── test_block_words.py            # 词库加载 + 匹配验证
├── src/
│   └── task_planner/
│       ├── abandon/                   # 🗄️ 归档：不参与运行，不进 wheel
│       │   ├── agent_legacy.py
│       │   ├── agent_nah.py
│       │   ├── async_runtime.py       # ⚠️ 旧常驻 loop 方案，已被 ADR 0009 取代
│       │   ├── config_old.py          # 旧的大宗 config.py
│       │   ├── dash_app_legacy.py
│       │   ├── database_legacy.py     # 原拼写保留
│       │   ├── good_addons_old.py     # 旧单文件版；现版本见 utils/good_addons/
│       │   ├── if_quart/
│       │   │   └── quart_app.py       # 早期 Quart 方案尝试
│       │   ├── llm_client_legacy.py
│       │   ├── _nodes_legacy.py
│       │   └── stream_manager_legacy.py
│       ├── config_ui/                 # ⚙️ 独立配置工具（端口 8051，不连 DB/LLM）
│       │   ├── app.py                 # Dash 实例 + 内嵌入口
│       │   ├── standalone_app.py      # 独立进程入口（task-planner-config）
│       │   ├── callbacks.py           # 保存 / 重置 / 重载
│       │   ├── form_builder.py        # 从 cog.hub.snapshot() 生成表单
│       │   ├── layout.py
│       │   └── writer.py              # 原子写 user.yaml / .env
│       ├── core/
│       │   ├── db/                    # MongoDB 数据层（Motor 异步）
│       │   │   ├── client.py          # AsyncIOMotorClient 生命周期 + 索引 + 懒初始化
│       │   │   ├── _helpers.py
│       │   │   ├── nodes.py           # nodes 数组操作
│       │   │   ├── plans.py           # Plan CRUD
│       │   │   ├── schema.py          # 清洗 / status 辅助 / validate_plan
│       │   │   └── tasks.py           # Task CRUD + 4 状态更新
│       │   └── graph/
│       │       ├── nodes/             # 图节点：一文件一职责
│       │       │   ├── intent.py      # 意图识别
│       │       │   ├── plan.py        # DAG 生成
│       │       │   ├── refine.py      # 节点细节细化（Semaphore 并发）
│       │       │   ├── save.py        # 持久化（DB 不可用可降级）
│       │       │   ├── render.py      # 流程图渲染
│       │       │   ├── execute.py     # 执行调度（interrupt 点）
│       │       │   ├── _executor.py   # 单节点执行 + 输出归一化
│       │       │   ├── cancel.py      # 取消节点
│       │       │   ├── direct.py      # 直通节点（无需规划时）
│       │       │   ├── retrieve.py    # 检索节点
│       │       │   ├── routes.py      # 条件路由（纯计算，无副作用）
│       │       │   ├── sanitize.py    # 横切：脱敏 / 视图过滤
│       │       │   └── _helpers.py
│       │       ├── schemas.py         # 🆕 Pydantic 值对象：IntentModel / NodeExecResult
│       │       ├── state.py           # TaskState 状态契约
│       │       └── workflow.py        # 图拓扑 + Checkpointer + 单例
│       ├── infrastructure/
│       │   ├── assets/                # Cytoscape 前端资源（Python 侧常量）
│       │   │   ├── cytoscape_js.py    # JS 模板 + GRAPH_CONFIGS
│       │   │   └── cytoscape_styles.py# 30+ 条样式规则
│       │   ├── cog/                   # 🧠 配置中枢（拆分包）
│       │   │   ├── entry.py           # ConfigEntry + Scope + Role
│       │   │   ├── guard.py           # 权限规则（scope / secret 校验）
│       │   │   ├── hub.py             # 门面 + reload()
│       │   │   ├── loader.py          # YAML → ConfigEntry（支持 from_env）
│       │   │   ├── registry.py        # @register_section 装饰器
│       │   │   ├── section.py         # ConfigSection 抽象基类
│       │   │   ├── sections/          # 7 个内置 section
│       │   │   │   ├── base.py
│       │   │   │   ├── dashscope.py
│       │   │   │   ├── llm.py
│       │   │   │   ├── mongo.py
│       │   │   │   ├── render.py
│       │   │   │   ├── runtime.py
│       │   │   │   └── security.py
│       │   │   ├── session.py         # 按角色代理的 CRUD 视图
│       │   │   └── store.py           # 底层增删改查 + clear
│       │   ├── llm/                   # LLM 调用封装（AsyncOpenAI + 按 loop 缓存）
│       │   │   ├── api.py             # 5 个业务接口（意图/规划/细化/执行/摘要）
│       │   │   ├── client.py          # AsyncOpenAI 单例 / Semaphore / aclose
│       │   │   ├── core.py            # 单次调用：重试 / 超时 / 流式
│       │   │   ├── json_utils.py      # 宽松 JSON 提取
│       │   │   ├── validator.py       # 响应结构校验
│       │   │   ├── errors.py          # 错误分类（可重试 / 永久失败）
│       │   │   └── mocks.py           # Mock 模式实现（USE_MOCK_LLM）
│       │   ├── prompts/               # Prompt 资源（.txt，由 loader 渲染）
│       │   │   ├── loader.py          # 加载 .txt → Template + render_template
│       │   │   ├── intent.txt
│       │   │   ├── planner.txt
│       │   │   ├── node_refine.txt
│       │   │   └── execute_node.txt
│       │   ├── session_store/         # 会话存储（可插拔，protocol 约束）
│       │   │   ├── protocol.py        # SessionStore Protocol
│       │   │   ├── in_memory_session_store.py
│       │   │   └── redis_session_store.py
│       │   ├── blocked_words.py       # 违禁词库：AC 自动机 + 白名单子串豁免
│       │   ├── config_helpers.py      # 配置读取辅助
│       │   ├── constants.py           # 枚举 / 状态码 / 颜色
│       │   ├── regexes.py             # 预编译正则
│       │   ├── logger_setup.py        # 日志：队列 + 线程，LOG_CONSOLE_LEVEL 可配
│       │   └── ui_styles.py           # Dash 内联样式
│       ├── main/
│       │   ├── app.py                 # 🎯 uvicorn 入口：Dash(backend="fastapi") + lifespan
│       │   ├── assets/
│       │   │   └── custom.css         # 全局样式（Dash 4.x 已移除 html.Style）
│       │   └── ui/                    # Dash UI（拆分包）
│       │       ├── layout.py          # 页面布局：新建任务 / 历史 / 配置抽屉入口
│       │       ├── callbacks/         # 回调分组
│       │       │   ├── new_task.py    # 提交规划、节点操作、执行控制
│       │       │   ├── history.py     # 历史列表与恢复
│       │       │   ├── export_cb.py   # 导出触发
│       │       │   ├── graph_js.py    # 前端 JS 片段（Cytoscape 交互）
│       │       │   ├── _helpers.py
│       │       │   └── __init__.py
│       │       ├── data_ops.py        # 数据解析 / 节点状态操作
│       │       ├── export.py          # JSON / DOT / HTML / SVG / PNG
│       │       └── constants.py       # HistorySelectResult 等视图常量
│       ├── services/
│       │   ├── agent/                 # Agent 主入口
│       │   │   ├── stream.py         # run_task_stream：图执行 + 双通道取消
│       │   │   ├── session.py        # TaskSession + 会话池
│       │   │   ├── commands.py       # 5 个用户命令（完成/跳过/失败/重试/取消）
│       │   │   ├── state.py          # make_initial_state
│       │   │   └── view.py           # 快照提取（is_graph_finished）
│       │   ├── stream/                # 流式任务生命周期
│       │   │   ├── launcher.py       # start_stream：重复启动防护
│       │   │   ├── cleaner.py        # StreamStateCleaner（_resume_locks 不泄漏）
│       │   │   ├── control.py        # resume_stream：覆盖清理 + 恢复
│       │   │   ├── state.py          # TaskStreamState
│       │   │   └── view.py           # 前端投影
│       │   └── view_model.py          # 领域对象 → 前端字段
│       ├── utils/                     # 独立工具（不依赖 LangGraph 类型）
│       │   ├── good_addons/           # 🧩 独立安全增强模块（可复制到任何项目）
│       │   │   ├── core.py            # 核心逻辑
│       │   │   ├── good.py            # 门面
│       │   │   ├── registry.py        # 增强项注册
│       │   │   ├── support/           # 框架适配层
│       │   │   │   ├── fastapi_support.py
│       │   │   │   └── uvicorn_support.py
│       │   │   └── README.md          # 该模块自带文档
│       │   ├── context.py             # OperationCancelled + cancel_event_var
│       │   ├── cytoscape_adapter.py   # DAG → Cytoscape 元素
│       │   ├── flowchart_pro.py       # 交互式 HTML 渲染
│       │   ├── cairoviz_export.py     # cairosvg 路径的静态导出
│       │   ├── pyvis_export.py        # pyvis 路径的静态导出（SVG/PNG/PDF/DOT）
│       │   └── presentation_utils.py  # 展示辅助（耗时/字数统计）
│       └── py.typed                   # PEP 561 类型标记
├── tests/
│   ├── conftest.py                    # 共享 fixture（单元 / 集成环境隔离）
│   ├── test_package/                  # 单元 + 集成（19 个文件）
│   │   ├── test_state_defaults.py     # state.py 默认值契约
│   │   ├── test_commands_contract.py  # commands feedback 键名契约
│   │   ├── test_config_contract.py    # cog 配置契约
│   │   ├── test_initial_state.py
│   │   ├── test_graph_finished.py     # 终态判定
│   │   ├── test_routes.py             # 路由函数（纯计算）
│   │   ├── test_json_extraction.py
│   │   ├── test_normalize_output.py
│   │   ├── test_executor_coerce.py    # _executor 输出归一化
│   │   ├── test_execute.py            # 执行冒烟：DB 降级 / RETRY / 三指针
│   │   ├── test_refine.py             # 细化：Semaphore / 取消
│   │   ├── test_save.py               # 持久化降级路径
│   │   ├── test_plan.py               # DAG 生成
│   │   ├── test_generate_plan.py
│   │   ├── test_resolve_target_index.py
│   │   ├── test_session_store.py
│   │   ├── test_redis_session_store.py
│   │   ├── test_evaluators.py
│   │   └── test_mongodb.py            # 43 个 MongoDB 集成测试（默认排除）
│   ├── eval_suite/                    # 评估套件测试（与 tools/ 实现对应）
│   │   ├── test_deterministic.py
│   │   ├── test_deterministic_scoring.py
│   │   ├── test_golden_generator_sanity.py
│   │   ├── test_jury.py
│   │   ├── test_runner_resilience.py
│   │   └── test_validator_edge_cases.py
│   ├── evaluation/                    # 评估器实现（被上面引用）
│   │   └── evaluators.py
│   └── abandon/                       # 🗄️ 归档：旧 Crucible 套件，不参与运行
│       └── old_eval_suite/
│           ├── crucible_eval.py
│           ├── dataset_manager.py
│           ├── hitl_reviewer.py
│           ├── run_evaluation.py
│           ├── test_eval_suite_wrapper.py
│           └── harness/
│               ├── agent_harness.py
│               ├── evaluators.py
│               └── reporters.py
└── tools/                             # 🔧 工具链（独立顶层包，非安装目标）
    └── eval_suite/                    # Crucible 评估引擎
        ├── __main__.py                # python -m tools.eval_suite 入口
        ├── cli.py                     # 命令行参数
        ├── errors.py
        ├── types.py                   # 评估数据类型
        ├── golden/
        │   ├── generator.py           # LLM 合成黄金标准
        │   └── validator.py           # 程序化校验 DAG 结构
        ├── runners/
        │   ├── agent_runner.py        # 跑 Agent 并收集轨迹
        │   └── trace.py               # 轨迹数据结构
        ├── scorers/
        │   ├── deterministic.py       # 确定性评分（结构/节点数/边数）
        │   └── llm_judge.py           # LLM 评委评分
        ├── jury/
        │   └── calibrated_judge.py    # 评委团聚合与校准
        ├── report/
        │   ├── html_report.py
        │   └── json_report.py
        └── hil/                       # Human-in-the-Loop 人工审查
            ├── dash_app.py            # 独立审查前端
            └── sheet.py               # 生成待审清单
```

______________________________________________________________________

## 🧪 开发与测试

### 测试

```bash
# 默认：只跑单元 + 非 eval + 非 integration（< 6 秒）
pytest

# 跑 MongoDB 集成测试（需要 docker compose up -d mongodb）
MONGO_DB=task_planner_test pytest tests/test_package/test_mongodb.py -m integration -v

# 跑 eval 评估套件（走真实 LLM，慢、耗 token）
pytest -m eval

# eval 走 Mock 模式（免费验证流程）
USE_MOCK_LLM=true pytest -m eval

# 只跑单元测试
pytest -m unit
```

| Marker | 说明 |
|---|---|
| `unit` | 纯逻辑测试，无 I/O，无 LLM，无 DB（213 passed） |
| `integration` | 集成测试，需外部服务（MongoDB / redis 等）——共 57 个（MongoDB + redis），日常 `pytest` 默认排除 |
| `eval-live` | 评估套件，默认走真实 LLM |
| `slow` | 慢速测试 |

**当前测试规模**：213 passed（单元）+ 57 deselected（integration / eval_live）。

### 代码质量

```bash
# 格式化
black src/ tests/
ruff check --fix src/ tests/

# 类型检查
pyright src/

# 一键全绿
black src/ tests/ && ruff check --fix src/ tests/ && pytest
```

### 端到端评估

```bash
pytest                                    # 不跑 eval_live
pytest -m eval_live --eval-live           # 只跑真实 LLM 评估
python -m tools.eval_suite                # CLI 方式（__main__.py）
python -m tools.eval_suite.hil.dash_app           # HIL 前端
```

______________________________________________________________________

## 🔧 故障排查

### ❌ `NameError: name 'task' is not defined`

**原因**：`services/agent/stream.py` 曾引用 `session.attach_runner(task)`，但 `task` 变量在该作用域不存在。

**修复**：删除该行——runner task 的生命周期由 `TaskStreamState` 管理。

### ❌ `Event loop is closed` 或后台任务被静默取消

**原因（旧架构）**：Dash WSGI backend 每次 async 回调创建一个一次性 loop。`asyncio.create_task` 的长期任务会在回调返回后立即被取消。

**修复**：迁移至 Dash 4.2 + FastAPI backend，回调直接运行在 uvicorn 持久 loop 上，`create_task` 任务自然跨回调存活。`async_runtime` 已废弃。

**验证是否生效**：

```bash
grep -rn "asyncio.create_task" src/task_planner/services/ --include="*.py" | grep -v "test"
# 期望：正常输出（create_task 是允许的）；不应再出现 async_runtime.submit
grep -rn "async_runtime" src/task_planner/services/ --include="*.py" | grep -v "test"
# 期望：无输出（async_runtime 已废弃）
```

### ❌ `[DB] ✅ MongoDB 连接成功` 日志看不到

**原因**：`logger_setup.py` 曾忽略 `LOG_CONSOLE_LEVEL` 配置（用 `DEBUG ? DEBUG : WARNING` 硬编码）。

**修复**：新增 `_resolve_console_level()`——优先级 `LOG_CONSOLE_LEVEL > (DEBUG ? DEBUG : WARNING)`。

**确认配置**：`.env` 里 `LOG_CONSOLE_LEVEL=INFO`。

### ❌ `ModuleNotFoundError: No module named 'task_planner'`

**原因**：未安装包或用了错误的 Python 解释器。

```bash
# 确认安装
pip show task-planner

# 或用模块方式运行
python -m task_planner.main.app
```

### 端口占用 / 启动失败

```bash
# 查看谁占用了 8050
lsof -ti:8050

# 杀掉占用进程
kill $(lsof -ti:8050)

# 或改端口
echo "DASH_PORT=8052" >> .env
```

### ❌ 浏览器打开但点击无反应

**排查**：F12 → Console 看 JS 报错；Network 看 `_dash-update-component` 请求。

**常见**：`assets/custom.css` 404（检查 `assets_folder` 路径）。

### ⚠️ 日志目录出现在 3 个地方（旧）

**现象（旧）**：

```text
./logs/task_planner.log
./src/logs/task_planner.log
./src/task_planner/logs/task_planner.log
```

**原因**：`LOG_DIR` 是相对路径，从不同 CWD 启动会写到不同位置。

**修复（推荐）**：`.env` 里显式指定绝对路径：

```bash
LOG_DIR=/abs/path/to/project/logs
```

清掉历史残留：

```bash
rm -rf src/logs/ src/task_planner/logs/
```

### ⚠️ 日志报 `违禁词库目录不存在`

**原因**：`data/blocked_words/` 目录为空或路径不对。

**修复**：

```bash
# 确认词库就位
ls data/blocked_words/ | head

# 确认加载器生效
python -c "
from task_planner.infrastructure.blocked_words import BLOCKED_WORDS
print(f'词条数: {len(BLOCKED_WORDS)}')
"

# 如需自定义路径
export BLOCKED_WORDS_DIR=/mnt/nfs/security/words
```

### ⚠️ `task-planner-config` 命令找不到

**原因**：`pyproject.toml` 的 `[project.scripts]` 未生效。

**修复**：

```bash
# 重新安装注册入口点
pip install -e .

# 确认入口点已注册
which task-planner-config
```

或直接用模块运行：

```bash
python -m task_planner.config_ui.app
```

### ⚠️ 配置工具改了值，主应用没反应

**原因**：两个进程持有各自的 hub 实例，通过文件系统间接通信。

**修复**：

- 主应用需重启才读新值（当前设计如此）
- 确认配置文件写对：

```bash
cat config/user.yaml
cat .env
```

### ⚠️ 配置工具显示的还是旧值

**原因**：hub 是「启动快照」，不实时刷盘。

**修复**：点配置工具的「🔄 重新加载」按钮，它会调 `hub.reload()`，从磁盘重读。

______________________________________________________________________

## ⚠️ 注意事项与已知限制

### 运行与部署

- **端口**：Dash 默认端口 **8050**（`DASH_HOST` / `DASH_PORT` 可覆盖）；7860 是 Gradio 的默认端口，本项目已弃用 Gradio，不要混用。
- **`.env` 生产要点**：生产模式下 `.env` 放宿主机、不进镜像，compose 用它注入环境变量；`.dockerignore` 已排除 `.env`，不会误打进镜像。
- **配置工具挂载**：config-ui 服务挂载 `.env` 到容器里可写（工具要能改密钥），生产环境慎用，可以只在内网开。
- **集成测试库名**：`MONGO_DB` 须以 `_test` 结尾才跑集成测试，否则跳过。

### 异步客户端的已知代价

Dash WSGI 一次性 loop 问题已解决，四层已统一到 uvicorn 持久 loop，`AsyncOpenAI` 与 Motor 均可跨回调复用。但 `AsyncOpenAI` / `asyncio.Lock` / `asyncio.Semaphore` 绑定创建时的 event loop，按 loop 缓存策略仍有如下代价：

- loop 变化时旧 client 绑定的 loop 已死，无法显式 `await close()`，连接池随 GC 回收，可能留 `ResourceWarning`；生产单 loop 不触发。
- 并发上限 `asyncio.Semaphore` 是**每 loop 独立**的，生产单 loop 场景等价于全局上限。
- `pytest-asyncio` 每用例新建 loop，靠 autouse fixture 调 `aclose_llm_client()` 在同 loop 内关闭来规避；测试侧因此不会遗留连接池。

### 工程约定与归档

**`CHANGELOG.md`**：项目采用 **per-module changelog**，每个模块的历史变更集中在 `CHANGELOG.md`。源文件顶部只保留模块职责说明、最新一条变更、指针 `⚠️ 完整变更历史见 CHANGELOG.md。`。目的是提升源文件可读性，历史追溯仍可查 `CHANGELOG.md` + `git log`。

**`good_addons.py`**：它没有被移除，而是被重构为**独立的 Web App 通用安全增强模块**（commit `f922862`：`feat(good_addons): 将 good_addons 变成一个事实性的 web app 通用安全增强独立模块`）。设计目标是可复制到其他 Dash / Flask 项目直接使用，因此作为"独立 drop-in 库"不参与 `scripts/changelog_migrate.py` 的集中迁移，Changelog 保留在文件内。现在生效的是 `utils/good_addons/` 子包，`abandon/good_addons_old.py` 是旧版实现，两者不要混淆。

**`async_runtime.py`**：已移入 `abandon/async_runtime.py`，运行路径（`services/`）无任何 import，不参与运行、不进 wheel。归档保留作回退基线，对应 ADR-0009 撤销条件第 4 条，万一 FastAPI backend 出问题可快速回退。

**`abandon/` 目录**：保留归档、不参与运行。理由：出奇怪 bug 时可 diff 出「是否重构引入」；`scripts/check_config_drift.py --old` 仍用它做基线；`pyproject.toml` 里 `[tool.setuptools.packages.find]` 设了 `exclude = ["task_planner.abandon*"]`，不会打包进 wheel。三条约定：`.gitignore` 里不要加 `abandon/`；`src/` 下所有代码不引用 `abandon.*`；`scripts/changelog_migrate.py` 已排除 `abandon/*`，不要迁移其 Changelog。

______________________________________________________________________

## 🗄️ 已废弃

本章集中存放已被新方案取代的旧架构、旧口径与旧行为，仅作演进留痕，不代表当前状态。

### 旧异步边界与决策链

关于「全链路异步」的决策链：ADR-0002 曾选 `AsyncOpenAI` + Motor 全链路异步，在 WSGI 一次性 loop 下 `httpx.AsyncClient` 绑 loop 失效而作废；ADR-0001 退回同步 pymongo + `async_runtime` 妥协；迁移 FastAPI backend（ADR-0009，2026-11-23 ~ 11-25）后 uvicorn 提供持久 loop，`AsyncOpenAI` 与 Motor 才真正落地。

随之废弃的具体旧方：

- **Dash WSGI backend**：每次回调创建一次性 loop，`asyncio.create_task` 任务被取消，引发 `Event loop is closed` / 后台任务静默取消；同步 pymongo 是当时的妥协方案（2026-10-14 从 Motor 迁走，2026-11-25 迁回 Motor 异步）。
- **`async_runtime`**：旧常驻 loop 方案，已移入 `abandon/async_runtime.py`；运行路径无 import，`pyproject.toml` 的 `[tool.setuptools.packages.find]` 已排除 `abandon*`，不进 wheel。
- **旧启动方式**：`app.run()` / Werkzeug 与旧的 `dash_app` 模块；当前为 `uvicorn task_planner.main.app:server`。
- **ADR-0001 / ADR-0002**：分别被 0009 与 0001 取代；`docs/adr/0009-fastapi-async-boundary.md` 是当前异步边界决策，`docs/DESIGN_task_context_v1.md` 与 `tests/abandon/old_eval_suite/`（旧 Crucible 套件）同为归档留痕。

### Gradio

本项目已弃用 Gradio（对应 `docs/adr/0003-gradio-to-dash.md` 的决策记录），7860 是 Gradio 默认端口，当前一律用 Dash 的 8050。`abandon/if_quart/quart_app.py` 是早期 Quart 方案尝试，同样不参与运行。

### 旧口径与旧行为

- **测试徽章与工程特性里的 `213 passed` /「213 单元测试 + 57 集成测试」**：旧口径，当前为 231 passed（单元）+ 44 deselected（integration / eval_live）。
- **`start_stream` 的「复用已有 runner」**：旧描述为"启动前先查 `_runner_tasks`，已存在且未完成则直接复用，不再新建"；2026-11-26 边界防御后改为重复启动直接 `raise RuntimeError`。
- **更新日志中 2026-10-14 的「DB 客户端从 Motor 迁移到同步 pymongo」**：旧 WSGI 架构下的妥协，已由 2026-11-25 的 FastAPI backend 迁移撤销；该行保留在更新日志中作为历史记录。

______________________________________________________________________

## 🤝 贡献

欢迎 Issue 和 PR。提交前请确保：

- `pytest` 全绿
- `ruff check` 无警告
- `pyright` 无实质影响 error
- 新增功能附带测试

______________________________________________________________________

## 🙏 致谢

本项目基于以下优秀技术构建：

- [LangGraph](https://langchain-ai.github.io/langgraph/) — 有向图状态机编排
- [Dash](https://dash.plotly.com/) / [Cytoscape](https://js.cytoscape.org/) — 交互式可视化
- [Motor](https://motor.readthedocs.io/) — 异步 MongoDB 驱动
- [openai-python](https://github.com/openai/openai-python) / [httpx](https://www.python-httpx.org/) — 异步 LLM 客户端（`AsyncOpenAI` + 自定义 `httpx.AsyncClient`）
- [uvicorn](https://www.uvicorn.org/) — ASGI 服务器，提供持久 event loop
- [pyvis](https://pyvis.readthedocs.io/) / [pydot](https://pypi.org/project/pydot/) / [cairosvg](https://cairosvg.org/) — 图渲染与导出
- [ruamel.yaml](https://pypi.org/project/ruamel.yaml/)（可选）— 配置工具保留 YAML 注释
- [Pydantic](https://docs.pydantic.dev/) — 值对象与配置校验

核心贡献者：**JiangDake**

______________________________________________________________________

## 📄 许可证

[GNU General Public License v3.0](https://www.gnu.org/licenses/gpl-3.0)

______________________________________________________________________

## ℹ️ 更新日志（项目级）

| 日期 | 主题 | 影响 |
|---|---|---|
| 2026-11-26 | 完善双通道取消清理与 start_stream 边界防御：`cancel_task` try/finally 保证 `release_thread_lock`；`_run_worker` finally 双清理；`start_stream` 重复启动直接 raise RuntimeError | `services/agent/commands.py` / `services/stream/launcher.py` |
| 2026-11-26 | 同步取消机制修复说明，重写 ARCH_FUTURE 为架构演进文档 | `docs/DESIGN_task_context_v2.md` / `docs/ARCH_FUTURE.md` |
| 2026-11-25 | 双通道取消、会话清理闭环与节点状态机修正：`_aborts` 注册表 + `register_abort`/`unregister_abort`；`cancel_task` 先硬取消再设 `cancel_event`；终态保护扩到 done/failed/skipped；防御性拷贝 | `services/agent/commands.py` / `services/stream/launcher.py` / `services/agent/session.py` / `services/stream/state.py` |
| 2026-11-25 | FastAPI backend 迁移收尾，统一异步边界：Dash 切 FastAPI，Motor 异步，shutdown 分步兜底，cleaner 改 lifespan | `main/app.py` / `core/db/client.py` / `infrastructure/llm/client.py` / `services/stream/cleaner.py` |
| 2026-11-25 | ADR-0009 按落地结果修订，TaskContext 设计拆 v1/v2 | `docs/adr/` / `docs/DESIGN_task_context*.md` |
| 2026-11-25 | TaskState 补充 task_id 可选字段，refine 节点清理 TODO | `core/graph/state.py` / `core/graph/nodes/refine.py` |
| 2026-11-25 | 修复配置项重复声明被静默丢弃与 section 未注册 | `infrastructure/cog/` |
| 2026-11-24 | good_addons 重构为独立模块（web app 通用安全增强） | `utils/good_addons/` 等 |
| 2026-11-23 | FastAPI backend 迁移系列：主应用迁移、DB 异步驱动、全链路适配、CI/test 调整等（首轮试迁移，后于 11-25 定型） | 见 ADR-0009 |
| 2026-10-14 | DB 客户端从 Motor 迁移到同步 pymongo（旧 WSGI 架构下的妥协） | `core/db/*` |
| 2026-10-14 | Changelog 集中至 `CHANGELOG.md` | 11 个源文件 |
| 2026-10-14 | `set_req_id` 有值复用——修复同任务多 req_id | `logger_setup.py` |
| 2026-10-14 | Pydantic 值对象引入（`IntentModel` / `NodeExecResult`） | `schemas.py` / `_executor.py` |
| 2026-10-14 | MongoDB 集成测试（43 个） | `tests/test_package/test_mongodb.py` |
| 2026-10-14 | `TaskSession` 死字段清理 + 双轨边界文档化 | `agent/session.py` / `docs/DESIGN_task_context_v1.md` |

架构决策文档：[`docs/ARCH_FUTURE.md`](docs/ARCH_FUTURE.md)（UI / 任务层边界演进）、[`docs/DESIGN_task_context_v2.md`](docs/DESIGN_task_context_v2.md)（TaskSession / TaskStreamState 双轨）；决策历史索引：`docs/adr/0000-index.md`。完整历史：`CHANGELOG.md` + `git log`。

______________________________________________________________________

Made with ❤️ by JiangDake
