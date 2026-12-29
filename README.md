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

> 这部分配置已经写好，但尚未在装有 Docker 的环境里实际构建和运行过；首次使用遇到问题时，请以本地启动方式为准。

整套服务（PostgreSQL、后端、前端）可以用一条命令启动：

```bash
cp .env.example .env   # 填写模型密钥，并更换 SECRET_KEY
docker compose up --build
```

启动后访问 http://localhost:8080 。首次运行某个角色时会在后端容器内下载向量模型，需要等待片刻；项目工作区和模型缓存保存在 `backend-data` 卷里，数据库保存在 `pgdata` 卷里。不带模型密钥也能启动和浏览，只是实际运行角色会失败。

## 使用流程

1. 注册并登录后创建项目，在项目描述里写清需求（角色提示词中可用 `{{project.requirement}}` 引用）。
2. 创建角色：填写名称、提示词，按需选择工具（`list_files` / `read_file` / `write_file` / `run_cmd`）和交接对象。先用「试运行」检查效果，「预览」模式不调用模型，只显示变量替换后的提示词。
3. 编排工作流并保存：每次保存生成一个新版本，历史版本可回看。
4. 在工作台选择工作流发起运行，实时查看时间线；遇到人工介入节点时填写内容继续运行。

## 界面预览

| 项目与工作区 | 角色编辑 |
| --- | --- |
| ![项目](docs/screenshots/02-projects.png) | ![角色](docs/screenshots/03-roles.png) |

| 工作流编排 | 工作台 |
| --- | --- |
| ![工作流](docs/screenshots/04-workflows.png) | ![工作台](docs/screenshots/05-workbench.png) |

其余页面：[登录](docs/screenshots/01-login.png)、[知识库](docs/screenshots/06-knowledge.png)、[设置](docs/screenshots/07-settings.png)。

## 示例工作流：需求到交付

1. 新建三个角色：产品经理（澄清需求）、开发工程师（编写代码，勾选 `list_files` / `read_file` / `write_file` / `run_cmd`）、评审员（检查实现是否符合需求）。
2. 新建工作流，依次添加三个「角色」节点，并把它们连线成一条链。
3. 如需人工把关，在开发和评审之间插入一个「人工介入」节点；运行到该节点时会暂停，等你在工作台输入意见后继续。
4. 以后每次运行前，系统会检索本项目以前完成的对话，把相关内容放进角色提示词的 `{{context.rag}}`，角色可以沿用之前的结论。

## 已知限制与后续计划

- 文件上传与文档导入尚未接入知识库，目前只有运行记录参与检索。
- 向量检索目前只在进程内进行，重启服务后首次运行会重建索引；切换到 PostgreSQL 后可改用 pgvector 持久化，这部分尚未实现。
- 角色之间按语义自动交接的群聊模式留待后续版本，第一版通过工作流连线加人工介入节点来控制流程。
- 评测集与自动化效果对比尚未建立。

## 目录结构

```text
backend/   FastAPI 服务：app/api（接口）、app/models（数据模型）、app/services（业务逻辑）、
           app/agents（角色与工具）、app/graph（工作流编译与循环保护）、app/rag（长记忆检索）、
           alembic（数据库迁移）、tests
frontend/  React 单页应用：src/pages 下每个页面对应一个文件，src/api.ts 封装全部接口
```

## 配置项

配置优先级：环境变量 > `backend/.env` 文件 > 默认值。

| 变量 | 说明 | 默认值 |
|---|---|---|
| `DATABASE_URL` | 数据库连接，SQLite 或 PostgreSQL | `sqlite+aiosqlite:///./data/app.db` |
| `SECRET_KEY` | 登录令牌签名密钥，部署时务必更换 | 内置开发值 |
| `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` | OpenAI 兼容接口的密钥、地址和模型名；密钥为空时无法调用模型 | 空、空、`gpt-4o-mini` |
| `DATA_DIR` | 数据目录：SQLite 文件、项目工作区、向量模型缓存 | `./data` |
| `CORS_ORIGINS` | 允许跨域访问的前端地址 | `http://localhost:5173` |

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
