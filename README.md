# Nue 🐦

> A bird-like LLM creature living in the Linux system.
>
> `Nue` 是一个基于 `NoneBot2` 构建的 QQ 多模态 Agent Bot：它把对话记忆、工具调用、媒体理解、数据库持久化和运行时扩展组织成了一套可继续演化的系统。

## Why Nue

- 🧠 **Agent-first**：核心交互由 `BaseAgent` 驱动，具备 memory、step loop、tool call、状态控制与卡死检测。
- 🛠️ **Tooling is a first-class citizen**：工具注册、工具集合、插件式加载都在代码里有清晰边界，适合继续扩展。
- 🖼️ **原生多模态输入链路**：文本、图片、语音、视频都能进入统一消息抽象层，图片可自动 caption，语音可自动转写。
- 🗃️ **持久性会话**：消息、内容、函数调用、评分与会话元信息均可持久化到 PostgreSQL，并结合 Redis 管理活跃态。
- 🔒 **为“能执行”预留了安全边界**：项目内建 Docker sandbox 抽象，可为后续执行型工具和隔离运行打基础。
- 🧩 **不只有 Bot 层**：它同时具备 Bot、Agent、Tool、Service、Model、Sandbox 多层结构，适合作为一个 AI 应用骨架继续生长。

## Features

### 面向使用者

- 支持 `OneBot V11` 适配器，面向 QQ 机器人场景
- 支持 `/help`、`/clear`、`/rate`、`/reboot` 等基础命令
- 支持私聊与群聊 `@nue` 触发
- 支持白名单、广播任务、主控账号等运行配置
- 支持自动保存会话、上下文清理与基础活跃态记录

### 面向开发者

- `Agent -> Tool -> LLM` 的可扩展调用链
- 自定义消息 schema，统一文本/图片/音频/视频 segment
- 数据层基于 `SQLAlchemy + PostgreSQL`
- 状态层基于 `Redis`
- 预留 `Sandbox` 与 `MCP` 配置能力
- 插件依赖解析、拓扑排序、相对依赖引用解析

## Architecture

`Nue` 的主链路可以概括成：

```text
QQ / OneBot Event
  -> NoneBot Matcher
  -> Service Layer
  -> Agent Runtime
  -> Tool Collection
  -> LLM / Sandbox
  -> PostgreSQL + Redis
```

### 1. Bot Layer

入口在 [`bot.py`](./bot.py) 和 [`core/main.py`](./core/main.py)：

- `bot.py` 负责初始化 `NoneBot2`、注册 `OneBot V11` adapter、从 `pyproject.toml` 加载插件
- `core/main.py` 负责命令、消息 matcher、广播调度、权限判断与消息入口分发

### 2. Service Layer

[`core/service/`](./core/service) 负责把“平台消息”变成“系统行为”：

- 用户与会话创建
- 多媒体附件落盘
- 图片描述与音频转写
- 构建/恢复 agent
- 将回复、评分、会话与函数调用写回数据库

### 3. Agent Runtime

[`core/nai/agent/base.py`](./core/nai/agent/base.py) 是核心：

- `run() -> step()` 的执行循环
- memory 管理
- tool call 执行
- stream / queue 输出
- stuck detection
- state machine：`IDLE / RUNNING / FINISHED / ERROR`

这让 `Nue` 更像一个可编排的 agent runtime，而不是单次请求响应式机器人。

### 4. Tool System

[`core/nai/tool/`](./core/nai/tool) 提供：

- `BaseTool`
- `ToolCollection`
- registry / registration
- plugin loader

当前内置的 `QuestionClassifier` 只是开始，这套结构本身才是项目更值得继续发展的部分。

### 5. Data & State

- `PostgreSQL`：持久化用户、会话、消息、消息内容、函数调用与评分
- `Redis`：管理活跃会话、锁、评分缓存、上下文辅助状态

其中数据库模型位于 [`core/models/`](./core/models)，Redis 初始化位于 [`core/extensions.py`](./core/extensions.py)。

### 6. Sandbox & Future Execution

[`core/nai/sandbox/`](./core/nai/sandbox) 提供了 Docker sandbox 抽象层。  
这意味着项目已经为让模型安全地调用执行能力留出了合理的系统边界。

## Quick Start

### Requirements

- Python `3.9+`（`pyproject.toml` 约束为 `>=3.9, <4.0`）
- Redis
- PostgreSQL
- 可用的 OneBot V11 上游
- 可用的 LLM API

### 1. Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure

项目通过 `NoneBot` 配置系统读取环境变量。  
本仓库代码中可以明确确认的项目级配置包括：

```env
# core/config.py
BOT_AT_NAME=@nue
MASTER=<your-qq-id>
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
WHITELIST_ENABLE=false
BROADCAST_ENABLE=false

# core/nai/config.py
LLM__MODEL=your-model
LLM__BASE_URL=https://your-llm-endpoint
LLM__API_KEY=your-api-key
LLM__MAX_TOKENS=4096
LLM__TEMPERATURE=1.0
LLM__API_TYPE=openai
LLM__API_VERSION=
```

此外你还需要根据所使用的插件完成以下配置：

- `OneBot V11` 连接配置
- `nonebot-plugin-orm` 的 PostgreSQL 连接配置
- `POSTGRES_PASSWORD` 等容器侧数据库环境变量
- 如需启用 sandbox / MCP，则补充对应配置段

如果你已经熟悉 `NoneBot2`，推荐直接按 `.env` / `.env.prod` 的方式管理这些变量。

### 3. Run

```bash
source .venv/bin/activate
python bot.py
```

### 4. Database Init

首次启动前可执行：

```bash
python manual_migrate.py
```

该脚本会检查 Alembic migration heads，并在需要时生成初始迁移并升级数据库。

## Docker

仓库包含 [`Dockerfile`](./Dockerfile) 与 [`entrypoint.sh`](./entrypoint.sh)：

- 基于多阶段构建
- 预编译 Python wheels
- 内置 `ffmpeg`、`postgresql-client`
- 安装 Playwright Chromium
- 容器启动时自动执行 `manual_migrate.py`

## Project Layout

```text
.
├── bot.py                     # NoneBot 入口
├── core/
│   ├── main.py                # matcher / command / scheduler
│   ├── config.py              # 插件级配置
│   ├── extensions.py          # Redis 生命周期
│   ├── service/               # 用户、会话、回复、评分等服务层
│   ├── models/                # SQLAlchemy ORM 模型
│   ├── nai/                   # Agent / Tool / LLM / Sandbox / Schema 核心
│   ├── nai_agents/            # NoneBot 场景下的 Agent 实现
│   ├── nai_tools/             # 工具实现
│   └── utils/                 # 音频、图片、Markdown、网页等辅助能力
├── manual_migrate.py          # 数据库初始化迁移
├── requirements.txt
└── Dockerfile
```

## Extensibility

### 添加新工具

1. 在 [`core/nai_tools/`](./core/nai_tools) 中实现继承 `BaseTool` 的工具
2. 在启动阶段注册到 `nai_tool_registry`
3. 将工具加入 `ToolCollection`
4. 在会话创建或 agent 初始化时暴露给模型

### 扩展 Agent 行为

你可以基于 [`core/nai/agent/base.py`](./core/nai/agent/base.py) 扩展：

- prompt 装配策略
- tool choice 策略
- stream 输出策略
- 结束条件
- 多模态模型切换逻辑

当前 [`core/nai_agents/nb_agent.py`](./core/nai_agents/nb_agent.py) 就演示了一个实际子类：当消息中包含图片时，自动切换到视觉模型。

### 扩展插件系统

[`core/nai/tool/plugin.py`](./core/nai/tool/plugin.py) 已经具备：

- manifest 发现
- 依赖校验
- 可选依赖
- 相对依赖解析
- 拓扑排序与循环检测

如果后续把工具生态继续做大，这部分会非常有价值。

## What Makes This Repo Interesting

很多 Bot 项目把所有逻辑堆在 handler 里，然后让模型“顺便回答”。  
`Nue` 走的是另一条路：把 Bot 平台、领域服务、消息 schema、agent runtime、tool system、数据存储和执行边界拆开。

这带来的好处是：

- 更容易演进为真正的 AI 应用
- 更容易引入新工具、新模型和新输入模态
- 更容易定位问题、替换组件和增加系统能力

如果你在找一个带有 `NoneBot` 场景约束、但内部结构更偏 Agent System 的项目骨架，`Nue` 是一个很值得继续打磨的起点。 🐦
