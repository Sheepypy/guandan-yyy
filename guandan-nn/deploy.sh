#!/usr/bin/env bash
# 在阿里云 ECS 上执行：构建镜像并启动服务（容器内外端口均为 7995）。
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "未找到 docker，请先安装 Docker Engine" >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "未找到 docker compose 插件，请先安装 Docker Compose" >&2
  exit 1
fi

docker compose up -d --build
docker compose ps
echo "部署完成：http://<ECS 公网 IP>:7995"
