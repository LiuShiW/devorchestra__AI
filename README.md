# DevOrchestra

可自定义角色与工作流的 AI 软件团队平台。用户可以创建任意数量的 AI 角色、用节点和连线编排协作流程，由这些角色完成从需求、架构、开发到评审和 QA 的软件开发过程。

## 功能

- 角色不限数量：自定义名称、提示词、模型、工具和交接对象
- 工作流编排：角色、并行、人工介入、条件、结束五类节点，按版本发布
- 实时运行时间线、断点续跑
- 服务端工作区、沙箱命令执行、ZIP 导入导出
- 基于 RAG 的长记忆检索

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12、FastAPI、SQLAlchemy 2、Alembic、JWT |
| 编排 | LangGraph |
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

## 测试

```bash
cd backend
python -m pytest tests -q
```

设置 `TEST_DATABASE_URL` 可让同一套测试在其他数据库上运行，CI 中会分别跑 SQLite 和 PostgreSQL。
