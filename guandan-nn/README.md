# 掼蛋 AI 对战（guandan-nn）

参考 `poker-game-fastrun-plus` 的 Vue 3 + FastAPI 构造，规则改用 DanKS 的掼蛋引擎。

- 后端：`src/api/` FastAPI 会话层 + `src/guandan/engine/` DanKS 规则引擎（进贡、还贡、接风、升级、过 A、逢人配）。
- 前端：`front/` Vue 3 + TypeScript + Vite + Pinia，四人牌桌、记牌器、推荐出牌与托管。
- 智能插牌：手牌按「手数最少」拆成牌型组（引擎 `first_actions` 枚举 + 随机重启贪心），组间留空隙显示；插过后出牌自动重算，领出时推荐直接按组序走。
- AI：默认使用 `models/top10_selector_v3_online.pt`（DanKS V3 Top10 在线权重），由 `DanKS/`、`DanKSPro/` 随工程内置推理；进贡/还贡阶段仍走规则策略。另保留 `rule-smart` / `rule-basic` 作为回退。

## 运行

```powershell
# 后端：模型推理需要 torch，使用本机带 CUDA/PyTorch 的 ComfyUI 内嵌 Python
& 'E:\ComfyUI\ComfyUI-0.43.0\python_embeded\python.exe' run_server.py

# 前端（另开终端，Node 由 fnm 管理时需先把 D:\fnm\node-versions\v26.8.1\installation 加入 PATH）
cd front
npm install
npm run dev
```

权重可用环境变量 `DANKS_CHECKPOINT` 覆盖；`DANKS_DEVICE` 默认为 `cpu`。

浏览器打开 `http://localhost:5173`。前端 `/api` 代理到 `127.0.0.1:8011`（8000 端口常被其他服务占用）。

## 接口

| 接口 | 说明 |
|---|---|
| `GET /api/models` | 可用 AI 模型 |
| `POST /api/game/start` | 开新局，body 可选 `{"model_name":"rule-smart"}` |
| `GET /api/game/{id}/state` | 当前公开状态 |
| `POST /api/game/{id}/action` | `{"card_ids":["S3","H3"]}`；空数组为过牌 |
| `GET /api/game/{id}/suggest` | 推荐动作（不落子）；插过牌且自己领出时按组牌方案给 |
| `GET /api/game/{id}/arrange` | 智能插牌：手牌拆成手数最少的牌型组，返回分组与重排顺序 |
| `POST /api/game/{id}/ai` | 替当前回合按规则 AI 出一步 |

## 验证

```powershell
& 'E:\ComfyUI\ComfyUI-0.43.0\python_embeded\python.exe' tests/smoke.py
& 'E:\ComfyUI\ComfyUI-0.43.0\python_embeded\python.exe' tests/smoke.py danks-v3-top10 1
cd front && npm run check && npm run build
```

规则引擎来自 DanKS-main，许可见 `src/guandan/LICENSE` 与 `src/guandan/NOTICE`。

## Docker 部署（阿里云 ECS，端口 7995）

镜像把前端构建产物和后端 API 放进同一个容器，对外只开 7995：页面走 `/`，接口走 `/api`。

本机一键推送到 ECS 并远程构建启动（需要能 SSH 到服务器）：

```bash
./push-to-aliyun.sh root@<ECS公网IP>            # 也可用 ~/.ssh/config 里的别名
```

或手动把工程复制到 ECS 的 `/opt/guandan-nn`，在服务器上执行：

```bash
cd /opt/guandan-nn
bash deploy.sh
```

ECS 安全组要放行 TCP 7995，然后访问 `http://<ECS公网IP>:7995`。

国内构建可指定镜像源（默认值已经是国内 pip 源）：

```bash
BASE_PREFIX=docker.m.daocloud.io/library/ \
NPM_REGISTRY=https://registry.npmmirror.com \
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
bash deploy.sh
```

如需换 PyTorch CPU 源，设置 `TORCH_INDEX_URL` 即可。

容器内可调环境变量：`PORT`（默认 7995）、`DANKS_DEVICE`（默认 cpu）、`DANKS_TORCH_THREADS`（默认 2）、`FRONT_DIST`（默认 `/app/front/dist`）。模型推理失败时会自动回退到规则策略，不会导致服务不可用。

## 前端素材

- 牌面用 `front/src/assets/cards-sprite.webp` 雪碧图（13 列 × 5 行）渲染，格子映射见 `front/src/components/Card.vue`；掼蛋的 `T`/`B`/`R` 与花色另做了适配，级牌/逢人配角标单独叠加。
- 三家对手是 LivLiv 2.5D 骨骼角色，素材在 `front/public/chars/`，组件为 `front/src/components/BotAvatar.vue`；WebGL2 不可用或加载失败时回退到 `front/src/assets/bots/*.webp` 静态立绘。
- 角色许可见 `front/public/chars/LICENSE.md`，**不属于本工程的 MIT 许可**：Max / Stella 为个人可商用（需署名），Kujira Q 为 CC BY-NC-SA 4.0（禁止商用）。LivLiv 免费播放器会在角色上显示水印。
