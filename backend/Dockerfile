# 后端镜像：安装依赖后再复制代码，代码变动时可以复用依赖层。
FROM python:3.12-slim

# 减少 PyTorch 等依赖的体积；fastembed 默认走 onnxruntime，不需要完整 GPU/CPU 版 Torch。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# 数据目录存放 SQLite 文件、项目工作区和向量模型缓存，挂载卷后容器重建数据不丢。
RUN mkdir -p /app/data
VOLUME ["/app/data"]

EXPOSE 8000

# 容器启动时先把表结构迁移到最新版本，再启动服务；不引入原生 SQL。
CMD ["sh", "-c", "python -m app.init_db && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
