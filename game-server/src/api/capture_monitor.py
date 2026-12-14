from datetime import datetime, timezone
from functools import lru_cache
import json
import os
import shutil
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .mobile_assist import recognize_frame
from .card_tracking import summarize_game, summarize_probe

router = APIRouter()
ROOT = Path(os.getenv("MOBILE_CAPTURE_DIR", Path(__file__).resolve().parents[2] / "mobile-captures")).resolve()
capture_lock = Lock()


def write_record(path, record):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def update_record(path, fields, *, missing_ok=False):
    with capture_lock:
        if not path.is_file():
            if missing_ok:
                return
            raise HTTPException(404, "未找到截图记录")
        record = json.loads(path.read_text(encoding="utf-8"))
        record.update(fields)
        write_record(path, record)


@lru_cache(maxsize=32)
def recover_opening_grid(path):
    # Older captures have a confirmed opening hand but no stored grid.
    request = Request({"type": "http", "headers": [(b"content-type", b"image/jpeg")]})
    opening = recognize_frame(request, path.read_bytes(), opening=True)
    return opening.get("opening_probe", {}).get("grid")


def identify(request, metadata):
    started = perf_counter()
    fields = {"recognition_pending": False}
    try:
        opening = metadata.stem == "0000"
        frame = metadata.with_suffix(".jpg").read_bytes()
        game_level = None
        opening_grid = None
        if not opening:
            first = json.loads(metadata.with_name("0000.json").read_text(encoding="utf-8"))
            opening_probe = first.get("recognition", {}).get("opening_probe", {})
            game_level = opening_probe.get("level")
            opening_grid = opening_probe.get("grid")
            if opening_probe.get("valid") and not opening_grid:
                opening_grid = recover_opening_grid(metadata.with_name("0000.jpg"))
        result = recognize_frame(request, frame, opening=opening, compare_table=not opening,
                                 game_level=game_level, opening_grid=opening_grid)
        fields["recognition"] = result
        probe = result.get("opening_probe" if opening else "table_probe")
        if not probe:
            fields["error"] = "模板识别未返回结果"
        elif "error" in probe:
            fields["error"] = probe["error"] or "模板识别失败"
        elif opening and not probe.get("valid"):
            fields["error"] = "开局手牌或级牌未通过完整性检查"
    except HTTPException as error:
        fields["error"] = error.detail
    except Exception as error:
        fields["error"] = str(error)
    fields["recognition_ms"] = round((perf_counter() - started) * 1000)
    update_record(metadata, fields, missing_ok=True)


def next_capture(game):
    folder = ROOT / str(game or uuid4())
    if game is None:
        folder.mkdir(parents=True)
        return folder, 0
    if not (folder / "0000.jpg").is_file():
        raise HTTPException(404, "未找到本局开局截图，请重新采集开局")
    return folder, max(int(item.stem) for item in folder.glob("*.json")) + 1


class CaptureFailure(BaseModel):
    game: UUID | None = None
    stage: Literal["screenshot", "save"]
    elapsed_ms: int = Field(ge=0)
    error: str = Field(min_length=1, max_length=500)


@router.post("/api/mobile/captures/failure", status_code=204)
def capture_failure(failure: CaptureFailure):
    with capture_lock:
        folder, turn = next_capture(failure.game)
        record = {
            "game": folder.name,
            "turn": turn,
            "time": datetime.now(timezone.utc).isoformat(),
            "elapsed_ms": failure.elapsed_ms,
            "capture_stage": failure.stage,
            "capture_error": failure.error,
        }
        write_record(folder / f"{turn:04d}.json", record)


@router.post("/api/mobile/captures")
def capture(
    request: Request,
    tasks: BackgroundTasks,
    game: UUID | None = None,
    frame: bytes = Body(media_type="image/jpeg"),
):
    if request.headers.get("content-type") != "image/jpeg" or not 0 < len(frame) <= 4_000_000:
        raise HTTPException(400, "截图格式或大小不支持")
    with capture_lock:
        folder, turn = next_capture(game)
        image = folder / f"{turn:04d}.jpg"
        metadata = image.with_suffix(".json")
        record = {
            "game": folder.name,
            "turn": turn,
            "path": str(image),
            "time": datetime.now(timezone.utc).isoformat(),
            "recognition_pending": True,
        }
        try:
            image.write_bytes(frame)
            write_record(metadata, record)
        except OSError as error:
            try:
                image.unlink(missing_ok=True)
            except OSError:
                pass
            raise HTTPException(500, "服务器未能保存截图或采集记录") from error
    tasks.add_task(identify, request, metadata)
    return record


@router.post("/api/mobile/captures/{game}/{turn}/timing", status_code=204)
def capture_timing(game: UUID, turn: int, elapsed_ms: int = Query(ge=0)):
    update_record(ROOT / str(game) / f"{turn:04d}.json", {"elapsed_ms": elapsed_ms})


@router.get("/api/mobile/captures/{game}/{turn}/image")
def capture_image(game: UUID, turn: int):
    path = ROOT / str(game) / f"{turn:04d}.jpg"
    if not path.is_file():
        raise HTTPException(404, "未找到截图")
    return FileResponse(path, media_type="image/jpeg")


@router.get("/api/mobile/captures")
def captures(game: UUID | None = Query(default=None)):
    with capture_lock:
        records_by_game = {
            opening.parent.name: [
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(opening.parent.glob("*.json"), key=lambda p: int(p.stem))
            ]
            for opening in ROOT.glob("*/0000.json")
        }
    if not records_by_game:
        return {"games": [], "records": [], "tracking": None, "tracking_probe": None}

    games = []
    for game_id, game_records in sorted(records_by_game.items(),
                                       key=lambda entry: entry[1][0].get("time") or "", reverse=True):
        probe_tracking = summarize_probe(game_records)
        opening = game_records[0].get("recognition", {}).get("opening_probe", {})
        recognized_turns = sum(
            bool(row.get("recognition", {}).get("table_probe", {}).get("plays"))
            for row in game_records[1:]
        )
        timestamp = game_records[0].get("time")
        games.append({
            "game": game_id,
            "time": timestamp,
            "turns": max(0, len(game_records) - 1),
            "screenshots": sum(bool(row.get("path")) for row in game_records),
            "recognized_turns": recognized_turns,
            "hand_count": len(opening.get("hand", [])),
            "level": opening.get("level"),
            "initialized": bool(probe_tracking and probe_tracking.get("initialized")),
        })

    selected_id = str(game) if game else games[0]["game"]
    if selected_id not in records_by_game:
        raise HTTPException(404, "未找到该对局")
    records = records_by_game[selected_id]
    return {
        "games": games,
        "selected_game": selected_id,
        "records": records,
        "tracking": summarize_game(records),
        "tracking_probe": summarize_probe(records),
    }


@router.delete("/api/mobile/captures/{game}", status_code=204)
def delete_capture_game(game: UUID):
    with capture_lock:
        remove_game_folder(ROOT / str(game))


def remove_game_folder(folder):
    if folder.resolve() != folder or folder.parent != ROOT or not folder.is_dir():
        raise HTTPException(404, "未找到该对局")
    try:
        shutil.rmtree(folder)
    except OSError as error:
        raise HTTPException(500, f"无法删除对局 {folder.name[:8]}：{error.strerror or error}") from error


@router.delete("/api/mobile/captures", status_code=204)
def clear_capture_games():
    with capture_lock:
        for opening in ROOT.glob("*/0000.json"):
            folder = opening.parent
            try:
                game = UUID(folder.name)
            except ValueError:
                continue
            if str(game) == folder.name:
                remove_game_folder(folder)


@router.get("/capture-monitor", include_in_schema=False)
def monitor():
    return FileResponse(Path(__file__).with_name("capture_monitor.html"))
