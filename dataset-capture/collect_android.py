"""Collect user-authorized screenshots, grouped by observed game boundaries."""
import cv2
import json
import os
import subprocess
import sys
import time
import statistics
from datetime import datetime
from pathlib import Path

import numpy as np
from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parent
TRAIN_ROOT = ROOT / 'train'
ADB = Path(os.environ['LOCALAPPDATA']) / 'Microsoft/WinGet/Packages/Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe/platform-tools/adb.exe'
INTERVAL = 8.0
FIRST_CHECK_SECONDS = 240.0
RECHECK_INTERVAL_SECONDS = 20.0
ocr = RapidOCR()
manifest = TRAIN_ROOT / 'captures.jsonl'
events = TRAIN_ROOT / 'events.jsonl'
ref_path = Path(os.environ['TEMP']) / 'codex-clipboard-696fbf7b-d7bd-4a5c-8dc3-0dc91128b153.png'
reference = cv2.imdecode(np.fromfile(str(ref_path), dtype=np.uint8), cv2.IMREAD_COLOR) if ref_path.exists() else None
close_template = reference[91:124, 1217:1249] if reference is not None else None
refund_ref = ROOT / 'game_0002/20261205_232524_849710_settlement.png'
refund_image = cv2.imdecode(np.fromfile(str(refund_ref), dtype=np.uint8), cv2.IMREAD_COLOR) if refund_ref.exists() else None
refund_close = refund_image[215:288, 1909:1982] if refund_image is not None else None


def event(kind, **fields):
    entry = {'time': datetime.now().astimezone().isoformat(timespec='seconds'), 'event': kind, **fields}
    with events.open('a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    print(json.dumps(entry, ensure_ascii=False), flush=True)


def grab():
    proc = subprocess.run([str(ADB), 'exec-out', 'screencap', '-p'], capture_output=True, timeout=20)
    if proc.returncode != 0 or not proc.stdout.startswith(b'\x89PNG\r\n\x1a\n'):
        raise RuntimeError('手机截屏失败：' + proc.stderr.decode(errors='replace'))
    image = cv2.imdecode(np.frombuffer(proc.stdout, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError('截图无法解码')
    return proc.stdout, image


def save(data, image, game, scene):
    directory = TRAIN_ROOT / f'game_{game:04d}'
    directory.mkdir(exist_ok=True)
    stamp = datetime.now().astimezone()
    name = f'{stamp.strftime("%Y%m%d_%H%M%S_%f")}_{scene}.png'
    path = directory / name
    path.write_bytes(data)
    with manifest.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'path': path.relative_to(TRAIN_ROOT).as_posix(), 'game': game, 'scene': scene,
                            'captured_at': stamp.isoformat(timespec='milliseconds'),
                            'width': image.shape[1], 'height': image.shape[0]}, ensure_ascii=False) + '\n')


def tap(x, y, image):
    h, w = image.shape[:2]
    subprocess.run([str(ADB), 'shell', 'input', 'tap', str(round(x*w)), str(round(y*h))], check=True, timeout=10)


def is_game(image):
    h, w = image.shape[:2]
    region = image[int(h*.2):int(h*.55), int(w*.3):int(w*.7)]
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    green = float(((hsv[:,:,0] >= 75) & (hsv[:,:,0] <= 105) & (hsv[:,:,1] > 80)).mean()) > .45
    if not green:
        return False
    # The lobby uses the same green felt background as the table. Require
    # card-like light surfaces in the hand area or central play area too.
    hsv_full = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hand = hsv_full[int(h*.70):int(h*.89), int(w*.15):int(w*.85)]
    center = hsv_full[int(h*.20):int(h*.70), int(w*.15):int(w*.85)]
    hand_cards = float(((hand[:,:,2] > 190) & (hand[:,:,1] < 70)).mean()) > .05
    center_cards = float(((center[:,:,2] > 190) & (center[:,:,1] < 70)).mean()) > .03
    return hand_cards or center_cards


def find_text(image, target, rect):
    x1, y1, x2, y2 = rect
    h, w = image.shape[:2]
    crop = image[int(y1*h):int(y2*h), int(x1*w):int(x2*w)]
    found, _ = ocr(crop)
    for box, text, confidence in found or []:
        if target in text and confidence > .85:
            cx = sum(p[0] for p in box) / len(box) + int(x1*w)
            cy = sum(p[1] for p in box) / len(box) + int(y1*h)
            return cx/w, cy/h
    return None


def find_ad_close(image):
    if refund_close is not None:
        h, w = image.shape[:2]
        scaled_full = cv2.resize(image, (2800, 1280))
        roi = scaled_full[150:350, 1750:2150]
        score = cv2.matchTemplate(roi, refund_close, cv2.TM_CCOEFF_NORMED)
        _, best, _, pos = cv2.minMaxLoc(score)
        if best >= .90:
            return (1750 + pos[0] + refund_close.shape[1]/2)/2800, (150 + pos[1] + refund_close.shape[0]/2)/1280
    if close_template is None:
        return None
    scaled = cv2.resize(image, (1424, 651))
    region = scaled[50:180, 1100:1370]
    score = cv2.matchTemplate(region, close_template, cv2.TM_CCOEFF_NORMED)
    _, best, _, pos = cv2.minMaxLoc(score)
    if best < .89:
        return None
    return (1100 + pos[0] + close_template.shape[1]/2)/1424, (50 + pos[1] + close_template.shape[0]/2)/651


def settlement_visible(image):
    h, w = image.shape[:2]
    region = image[int(.816*h):int(.915*h), int(.322*w):int(.465*w)]
    return region.size and cv2.cvtColor(region, cv2.COLOR_BGR2HSV)[:, :, 2].mean() > 150


def count_images():
    if not manifest.exists():
        return 0
    rows = (json.loads(line) for line in manifest.read_text(encoding='utf-8').splitlines() if line.strip())
    return sum(row['scene'] in ('board', 'opening', 'timed_capture') for row in rows)


def main():
    TRAIN_ROOT.mkdir(parents=True, exist_ok=True)
    game, finished, state = 1, 0, 'playing'
    partial_games = {1, 3, 5, 8, 9, 10}  # Capture began late or was interrupted in these games.
    pause_at_settlement = '--pause-at-settlement' in sys.argv
    continue_signal = ROOT / 'continue_collection'
    if continue_signal.exists():
        continue_signal.unlink()
    durations = []
    game_started = time.monotonic()
    checked_slot = -1
    if '--resume' in sys.argv and events.exists():
        previous = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
        starts = {row['game']: datetime.fromisoformat(row['time']) for row in previous if row['event'] == 'game_started'}
        ends = {row['game']: datetime.fromisoformat(row['time']) for row in previous if row['event'] == 'game_finished'}
        durations = [(ends[g] - starts[g]).total_seconds() for g in sorted(starts.keys() & ends.keys()) if g not in partial_games]
        finished = sum(g not in partial_games for g in ends)
        if starts:
            game = max(starts)
            if game in ends:
                state = 'waiting'
            else:
                elapsed = (datetime.now().astimezone() - starts[game]).total_seconds()
                game_started = time.monotonic() - max(0, elapsed)
        event('resume', game=game, finished=finished, complete_durations=durations)
    else:
        event('start', interval_seconds=INTERVAL, game=game)
    last_status = time.monotonic()
    waiting_since = time.monotonic() if state == 'waiting' else None
    last_switch_attempt = 0.0
    while count_images() <= 500 or finished <= 15:
        if state == 'user_pause':
            if continue_signal.exists():
                continue_signal.unlink()
                state = 'waiting'
                waiting_since = time.monotonic()
                last_switch_attempt = 0.0
                event('user_resumed_after_settlement', game=game)
            else:
                time.sleep(1)
                continue
        started = time.monotonic()
        try:
            data, image = grab()
            # Minimize image analysis: check four minutes into each game,
            # then every 20 seconds until a state transition is confirmed.
            if state == 'playing':
                elapsed = time.monotonic() - game_started
                slot = int((elapsed - FIRST_CHECK_SECONDS) // RECHECK_INTERVAL_SECONDS) if elapsed >= FIRST_CHECK_SECONDS else -1
                if slot < 0 or slot <= checked_slot:
                    save(data, image, game, 'timed_capture')
                    if time.monotonic() - last_status >= 55:
                        event('progress', screenshots=count_images(), completed_games=finished, state='timed_capture')
                        last_status = time.monotonic()
                    time.sleep(max(0, INTERVAL - (time.monotonic() - started)))
                    continue
                checked_slot = slot
                event('scheduled_check', game=game, elapsed_seconds=round(elapsed, 1),
                      first_check_seconds=FIRST_CHECK_SECONDS, repeat_interval_seconds=RECHECK_INTERVAL_SECONDS)
            board = is_game(image)
            if not board and any(
                    find_text(image, phrase, (.12, .1, .88, .88)) for phrase in ('豆子不够', '豆子不足')):
                event('insufficient_beans', game=game, screenshots=count_images(), completed_games=finished)
                return 0
            if state == 'playing' and board:
                save(data, image, game, 'board')
            elif state == 'playing' and not board:
                start_button = find_text(image, '开始游戏', (.32, .58, .70, .78))
                network_notice = find_text(image, '网络不稳定', (.25, .38, .75, .60))
                if start_button and not network_notice:
                    save(data, image, game, 'lobby')
                    tap(*start_button, image)
                    event('start_from_lobby', game=game)
                    state = 'waiting'
                    waiting_since = time.monotonic()
                    last_switch_attempt = time.monotonic()
                    time.sleep(2)
                    continue
                close = find_ad_close(image)
                if close:
                    save(data, image, game, 'ad')
                    tap(*close, image)
                    event('closed_ad', game=game)
                    time.sleep(2)
                    continue
                # Only an OCR-confirmed settlement button counts as a completed game.
                button = find_text(image, '换桌', (.25, .72, .55, .97)) if settlement_visible(image) else None
                if button:
                    save(data, image, game, 'settlement')
                    if game not in partial_games:
                        finished += 1
                        durations.append(time.monotonic() - game_started)
                    event('game_finished', game=game, finished=finished, screenshots=count_images(), complete=game not in partial_games)
                    if pause_at_settlement:
                        state = 'user_pause'
                        event('paused_for_user', game=game, message='结算画面已停住；用户操作后发出继续信号')
                    else:
                        tap(*button, image)
                        state = 'waiting'
                        waiting_since = time.monotonic()
                        last_switch_attempt = waiting_since
            elif state == 'waiting' and board:
                # Avoid recording the next session until a visible hand is dealt.
                h, w = image.shape[:2]
                bottom = image[int(.70*h):int(.89*h), int(.15*w):int(.85*w)]
                white = (bottom.min(axis=2) > 150).mean()
                if white > .10:
                    game += 1
                    save(data, image, game, 'opening')
                    if not find_text(image, '取消托管', (.35, .75, .65, .9)):
                        tap(.075, .06, image)
                        time.sleep(1)
                        menu_data, menu = grab()
                        control = find_text(menu, '托管', (.04, .20, .14, .38))
                        if not control:
                            save(menu_data, menu, game, 'unrecognized_menu')
                            event('attention', reason='未识别托管按钮，已停止以避免误操作', game=game)
                            return 2
                        tap(*control, menu)
                    state = 'playing'
                    game_started = time.monotonic()
                    checked_slot = -1
                    event('game_started', game=game)
            elif state == 'waiting' and not board:
                close = find_ad_close(image)
                if close:
                    tap(*close, image)
                    event('closed_ad', game=game)
                    time.sleep(2)
                    continue
                if settlement_visible(image) and time.monotonic() - last_switch_attempt >= 20:
                    button = find_text(image, '换桌', (.25, .72, .55, .97))
                    if button:
                        tap(*button, image)
                        event('retry_change_table', game=game)
                        last_switch_attempt = time.monotonic()
                # Advertisements vary; stop instead of clicking an unverified button.
                if waiting_since is not None and time.monotonic() - waiting_since > 90:
                    save(data, image, game, 'waiting_attention')
                    event('attention', reason='换桌后等待超过90秒，可能出现弹窗', game=game)
                    return 3
            if time.monotonic() - last_status >= 55:
                event('progress', screenshots=count_images(), completed_games=finished, state=state)
                last_status = time.monotonic()
        except Exception as exc:
            event('error', reason=str(exc), game=game)
            return 1
        time.sleep(max(0, INTERVAL - (time.monotonic() - started)))
    event('complete', screenshots=count_images(), completed_games=finished)
    return 0


if __name__ == '__main__':
    sys.exit(main())
