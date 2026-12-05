# 单镜像：Node 构建前端产物，Python 运行时同时提供前端静态文件和后端 API。
# 国内 ECS 构建示例：
#   docker build --build-arg BASE_PREFIX=docker.m.daocloud.io/library/ \
#     --build-arg NPM_REGISTRY=https://registry.npmmirror.com -t guandan-nn:latest .

ARG BASE_PREFIX=

FROM ${BASE_PREFIX}node:22-alpine AS frontend
WORKDIR /build/front
ARG NPM_REGISTRY=https://registry.npmjs.org
COPY front/package.json front/package-lock.json ./
RUN npm install --registry="$NPM_REGISTRY" --no-audit --no-fund --loglevel=error
COPY front/ ./
RUN npx --no-install vite build

FROM ${BASE_PREFIX}python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=7995 \
    FRONT_DIST=/app/front/dist \
    DANKS_DEVICE=cpu \
    DANKS_TORCH_THREADS=2

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

WORKDIR /app
COPY requirements.txt ./
# torch 依赖从国内 pip 源装，torch 本体再从 CPU 源装，避免 CPU 源拖小文件
RUN pip install --index-url "$PIP_INDEX_URL" -r requirements.txt \
 && pip install --index-url "$PIP_INDEX_URL" numpy filelock sympy networkx jinja2 fsspec \
 && pip install --no-deps --index-url "$TORCH_INDEX_URL" torch

COPY run_server.py ./
COPY src ./src
COPY DanKS ./DanKS
COPY DanKSPro ./DanKSPro
COPY models ./models
COPY --from=frontend /build/front/dist ./front/dist

EXPOSE 7995

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7995/api/models', timeout=4)" || exit 1

CMD ["python", "run_server.py"]
