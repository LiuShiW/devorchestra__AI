# DevOrchestra

可自定义角色与工作流的 AI 软件团队平台。用户可以创建任意数量的 AI 角色、用节点和连线编排协作流程，由这些角色完成从需求、架构、开发到评审和 QA 的软件开发过程。

## 功能

- 角色不限数量：自定义名称、提示词、模型、工具和交接对象
- 工作流编排：角色、并行、人工介入、条件、结束五类节点，按版本发布
- 实时运行时间线（SSE 推送，支持断线续传）、人工介入后续跑
- 服务端工作区、沙箱命令执行、ZIP 导入导出
- 基于 RAG 的长记忆检索

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12、FastAPI、SQLAlchemy 2、Alembic、JWT |
| 编排 | LangGraph |
| 检索 | fastembed（`BAAI/bge-small-zh-v1.5`） |
| 前端 | React 18、TypeScript、Vite、Tailwind CSS |
| 数据库 | SQLite（默认），可切换 PostgreSQL |

## 快速开始

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
python -m app.init_db          # 创建/升级数据库表
uvicorn app.main:app --reload  # http://localhost:8000/docs
```

数据库后端由环境变量 `DATABASE_URL` 决定，默认使用 SQLite；切换到 PostgreSQL 只需修改该变量。

### 实时进度

启动运行时传 `"stream": true`，接口立即返回，运行在后台执行，进度通过 SSE 接口获取：

```bash
# 请求头 Authorization: Bearer <token>，或使用 ?token=<token>（浏览器 EventSource 不能设置请求头）
curl -N -H "Authorization: Bearer <token>" http://localhost:8000/api/workflows/runs/<run_id>/events
```

事件按顺序推送：`run_started` → `node_started`（节点开始）→ `tool_call` / `tool_result`（工具调用）→ `turn`（角色发言）→ `branch`（条件分支走向）→ `run_finished` 或 `run_failed`。每条事件带递增的 `seq`，断线后带上请求头 `Last-Event-ID` 重连即可从断点续传。运行进入人工介入时推送 `run_interrupted`，此时流保持打开；调用续跑接口（同样可传 `"stream": true`）后会继续推送后续事件。

事件记录保存在数据库中（`run_events` 表），断线重连、服务重启后都能完整重放；进程内存中另外保留最近 1000 条用于快速推送。

### 长记忆检索

每次运行节点时，系统会把该项目下已完成运行的对话整理成项目记忆，再按本次运行的需求检索出最相关的内容，和需求一起交给角色。3000 字以内的短记忆整段保留，超过的长记忆切片后用 `BAAI/bge-small-zh-v1.5`（fastembed，首次使用时自动下载到数据目录）做向量检索，取最相关的 5 段。索引按用户和项目隔离；检索出错时长记忆退化为截断保留，运行照常进行，事件流里会多一条 `retrieval` 事件，其中的 `degraded` 为 `true`。

### 前端

```bash
cd frontend
npm install
npm run dev    # http://localhost:5173，/api 请求自动转发到后端 8000 端口
npm run build  # 产物在 frontend/dist/
```

页面包括登录、项目（需求编辑、工作区文件浏览与编辑、沙箱命令、ZIP 导入导出）、角色（提示词、模型、工具、交接对象，支持试运行和提示词预览）、工作流（表单编排五类节点，也可直接编辑 JSON，保存即生成新版本）、工作台（实时时间线、人工介入、历史运行）、知识库和设置。

## 使用 Docker Compose 部署

整套服务（PostgreSQL、后端、前端）可以用一条命令启动：

```bash
cp .env.example .env   # 填写模型密钥，并更换 SECRET_KEY
docker compose up --build
```

启动后访问 http://localhost:8080 。首次运行某个角色时会在后端容器内下载向量模型，需要等待片刻；项目工作区和模型缓存保存在 `backend-data` 卷里，数据库保存在 `pgdata` 卷里。不带模型密钥也能启动和浏览，只是实际运行角色会失败。

## 测试

```bash
cd backend
python -m pytest tests -q
```

设置 `TEST_DATABASE_URL` 可让同一套测试在其他数据库上运行，CI 中会分别跑 SQLite 和 PostgreSQL。

## 开发规范

- 代码注释和 git 提交说明统一使用简洁的中文。
- 代码注释统一使用简洁的中文：模块用 docstring 说明用途，函数、类和关键逻辑说明「做什么、为什么这样做」，不逐行翻译代码；复杂或不易理解的代码块必须有注释。
- 数据库连接只通过 `backend/app/core/config.py` 的 `DATABASE_URL` 配置，模型只使用 SQLAlchemy 通用类型，表结构变更通过 Alembic 迁移管理。
- 唯一例外是 `backend/alembic.ini`：Alembic 命令行按系统默认编码读取它，Windows 下写入中文注释会导致解码失败，因此该文件保持纯 ASCII。
