#!/usr/bin/env bash
# 本机执行，把工程传到阿里云 ECS 并远程构建启动。
# 用法：./push-to-aliyun.sh <ssh别名或IP> [远端目录，默认 /opt/guandan-nn]
set -euo pipefail

TARGET="${1:?请提供 ECS 的 SSH 别名或 IP，例如 root@1.2.3.4}"
REMOTE_DIR="${2:-/opt/guandan-nn}"

tar --exclude=.git \
    --exclude=.workbuddy \
    --exclude=.pydeps \
    --exclude=front/node_modules \
    --exclude=front/dist \
    --exclude='**/__pycache__' \
    -czf - . \
  | ssh "$TARGET" "mkdir -p '$REMOTE_DIR' && tar -xzf - -C '$REMOTE_DIR' && cd '$REMOTE_DIR' && bash deploy.sh"
