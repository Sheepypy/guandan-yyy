import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .models import (
    ActionRequest,
    ArrangeModel,
    GameStartRequest,
    GameStateModel,
    ModelChangeRequest,
    ThinkingModel,
)
from .model_policy import MODEL_NAME, get_model_policy
from .session import SessionManager
from .ai import AiPolicy
from .mobile_assist import router as mobile_router
from .capture_monitor import router as capture_router
from .rank_rollout import RANK_SCORE_MODEL

ROOT = Path(__file__).resolve().parents[2]
FRONT_DIST = Path(os.getenv("FRONT_DIST", ROOT / "front" / "dist"))

app = FastAPI(title="掼蛋 AI 对战服务", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

sessions = SessionManager()
MODELS = [MODEL_NAME, "rule-smart", "rule-basic"]
RECOMMENDATION_MODELS = [RANK_SCORE_MODEL, *MODELS]


@app.on_event("startup")
def warmup_model():
    """启动时把模型加载好，避免第一次托管/AI 出牌卡十几秒。"""
    try:
        get_model_policy().warmup()
    except Exception as exc:
        print(f"[AI] 模型预热失败，首次推理仍会加载：{exc}")


@app.get("/api/models")
def get_models() -> list[str]:
    return MODELS


@app.get("/api/recommendation-models")
def get_recommendation_models() -> list[str]:
    return RECOMMENDATION_MODELS


@app.post("/api/game/start", response_model=GameStateModel)
def start_game(request: GameStartRequest | None = None):
    model_name = request.model_name if request else None
    if model_name and model_name not in MODELS:
        raise HTTPException(status_code=400, detail="未知 AI 模型")
    recommendation_model = request.recommendation_model if request else None
    if recommendation_model is not None and recommendation_model not in RECOMMENDATION_MODELS:
        raise HTTPException(status_code=400, detail="未知推荐模型")
    return sessions.create(model_name, recommendation_model).to_dto()


@app.get("/api/game/{game_id}/state", response_model=GameStateModel)
def get_state(game_id: str):
    try:
        return sessions.get(game_id).to_dto()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/game/{game_id}/model")
def change_model(game_id: str, request: ModelChangeRequest):
    if request.model_name not in RECOMMENDATION_MODELS:
        raise HTTPException(status_code=400, detail="未知 AI 模型")
    session = _get(game_id)
    if session.game_over or session.table.state.current_pos != 0:
        raise HTTPException(status_code=400, detail="只能在自己回合切换模型")
    session.recommendation_policy = AiPolicy(request.model_name)
    return {"model_name": request.model_name}


@app.post("/api/game/{game_id}/action", response_model=GameStateModel)
def player_action(game_id: str, request: ActionRequest):
    session = _get(game_id)
    try:
        return session.human_action(request.card_ids, request.action_index)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/game/{game_id}/suggest", response_model=ThinkingModel)
def suggest(game_id: str, rank_scores: bool = False):
    session = _get(game_id)
    try:
        return session.suggest(rank_scores=rank_scores)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/game/{game_id}/arrange", response_model=ArrangeModel)
def arrange(game_id: str):
    session = _get(game_id)
    try:
        return session.arrange()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/game/{game_id}/ai", response_model=GameStateModel)
def trigger_ai(game_id: str):
    session = _get(game_id)
    try:
        return session.auto_play()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _get(game_id: str):
    try:
        return sessions.get(game_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


app.include_router(capture_router)
app.include_router(mobile_router, prefix="/api/mobile")
# Older Android builds send scan and score requests without the API prefix.
app.include_router(mobile_router, include_in_schema=False)


# 单容器部署时由 FastAPI 一并托管构建好的前端；本地开发仍走 Vite dev server。
if FRONT_DIST.is_dir():

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        root = FRONT_DIST.resolve()
        target = (root / full_path).resolve()
        if target != root and root in target.parents and target.is_file():
            return FileResponse(target)
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        index = root / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="前端文件不存在")
