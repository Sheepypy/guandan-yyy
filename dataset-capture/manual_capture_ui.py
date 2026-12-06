"""Small ADB screenshot collector for manually played test games."""

from __future__ import annotations

import json
import os
import queue
import shutil
import struct
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk


ROOT = Path(__file__).resolve().parent
TEST_ROOT = ROOT / "test"
MANIFEST = TEST_ROOT / "captures.jsonl"
EVENTS = TEST_ROOT / "events.jsonl"
DEFAULT_INTERVAL_SECONDS = 8


def locate_adb() -> Path | None:
    on_path = shutil.which("adb")
    if on_path:
        return Path(on_path)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        package_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        candidates = sorted(package_root.glob("Google.PlatformTools_*/platform-tools/adb.exe"))
        if candidates:
            return candidates[-1]
    return None


def append_jsonl(path: Path, item: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")


def png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("ADB 返回的数据不是有效 PNG")
    return struct.unpack(">II", data[16:24])


class ManualCaptureApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("掼蛋测试样本采集")
        self.root.geometry("720x500")
        self.root.minsize(640, 440)

        self.adb = locate_adb()
        self.devices: list[str] = []
        self.device_var = tk.StringVar()
        self.status_var = tk.StringVar(value="正在检查 ADB 设备…")
        self.game_var = tk.StringVar(value="当前局：未创建")
        self.count_var = tk.StringVar(value="本局截图：0")
        self.interval_var = tk.IntVar(value=DEFAULT_INTERVAL_SECONDS)
        self.current_game: int | None = None
        self.capture_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.capture_count = 0
        self.capturing = False
        self.stopping = False
        self.capture_error: str | None = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_devices()
        self.root.after(120, self._poll_messages)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=18)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="人工对局截图采集", font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        ttk.Label(
            outer,
            text="人工样本会写入 dataset-capture/test；每局分目录保存 PNG。",
        ).pack(anchor="w", pady=(4, 14))

        device_row = ttk.Frame(outer)
        device_row.pack(fill="x", pady=(0, 10))
        ttk.Label(device_row, text="ADB 设备：").pack(side="left")
        self.device_combo = ttk.Combobox(device_row, textvariable=self.device_var, state="readonly", width=34)
        self.device_combo.pack(side="left", padx=(0, 8))
        ttk.Button(device_row, text="刷新设备", command=self.refresh_devices).pack(side="left")
        ttk.Label(device_row, text="截图间隔（秒）：").pack(side="left", padx=(20, 4))
        ttk.Spinbox(device_row, from_=2, to=60, textvariable=self.interval_var, width=5).pack(side="left")

        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(4, 12))
        self.new_game_button = ttk.Button(buttons, text="1. 开始新局", command=self.start_new_game)
        self.new_game_button.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=10)
        self.start_button = ttk.Button(buttons, text="2. 开始采集", command=self.start_capture, state="disabled")
        self.start_button.pack(side="left", fill="x", expand=True, padx=6, ipady=10)
        self.end_button = ttk.Button(buttons, text="3. 结束采集", command=self.end_capture, state="disabled")
        self.end_button.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=10)

        info = ttk.LabelFrame(outer, text="当前状态", padding=12)
        info.pack(fill="x", pady=(0, 12))
        ttk.Label(info, textvariable=self.status_var, wraplength=650).pack(anchor="w")
        ttk.Label(info, textvariable=self.game_var).pack(anchor="w", pady=(6, 0))
        ttk.Label(info, textvariable=self.count_var).pack(anchor="w", pady=(3, 0))

        log_frame = ttk.LabelFrame(outer, text="采集记录", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log_box = tk.Text(log_frame, height=10, wrap="word", state="disabled", font=("Consolas", 9))
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _log(self, text: str) -> None:
        stamp = datetime.now().astimezone().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{stamp}] {text}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _write_event(self, event: str, **fields: object) -> None:
        append_jsonl(EVENTS, {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "event": event,
            "source": "manual",
            **fields,
        })

    def refresh_devices(self) -> None:
        if self.adb is None:
            self.status_var.set("未找到 adb。请安装 Android Platform Tools，或将 adb 加入 PATH。")
            self.device_combo["values"] = []
            self._log("未找到 adb 可执行文件。")
            self._sync_buttons()
            return
        try:
            result = subprocess.run(
                [str(self.adb), "devices", "-l"], capture_output=True, timeout=10, check=False
            )
            output = result.stdout.decode("utf-8", errors="replace")
            online: list[str] = []
            other: list[str] = []
            for line in output.splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2:
                    (online if parts[1] == "device" else other).append(parts[0])
            self.devices = online
            self.device_combo["values"] = online
            if online:
                if self.device_var.get() not in online:
                    self.device_var.set(online[0])
                self.status_var.set(f"ADB 已连接：{len(online)} 台设备。")
                self._log("已连接设备：" + ", ".join(online))
            else:
                self.device_var.set("")
                suffix = "；检测到未授权/离线设备：" + ", ".join(other) if other else ""
                self.status_var.set("未检测到已授权的手机。请连接 USB 并允许手机上的 USB 调试。" + suffix)
                self._log("未检测到可用设备。")
        except Exception as exc:
            self.status_var.set(f"检查 ADB 设备失败：{exc}")
            self._log(f"ADB 检查失败：{exc}")
        self._sync_buttons()

    def _selected_device(self) -> str:
        serial = self.device_var.get().strip()
        if self.adb is None or not serial:
            raise RuntimeError("请先连接并选择一台 ADB 设备")
        return serial

    def _next_game_number(self) -> int:
        existing = [
            int(path.name[5:])
            for path in TEST_ROOT.glob("game_*")
            if path.is_dir() and path.name.startswith("game_") and path.name[5:].isdigit()
        ]
        return max(existing, default=0) + 1

    def start_new_game(self) -> None:
        if self.capturing or self.stopping or self.current_game is not None:
            return
        try:
            serial = self._selected_device()
            game = self._next_game_number()
            directory = TEST_ROOT / f"game_{game:04d}"
            directory.mkdir(parents=True, exist_ok=False)
            self.current_game = game
            self.capture_count = 0
            self.game_var.set(f"当前局：{game:04d}（设备 {serial}）")
            self.count_var.set("本局截图：0")
            self.status_var.set("新局已登记。请在手机上开始对局，发牌后点击“开始采集”。")
            self._write_event("game_prepared", game=game, device=serial)
            self._log(f"已准备第 {game:04d} 局，目录：{directory}")
            self._sync_buttons()
        except Exception as exc:
            messagebox.showerror("无法开始新局", str(exc), parent=self.root)

    def _capture_and_save(self, serial: str, game: int, scene: str) -> dict:
        assert self.adb is not None
        result = subprocess.run(
            [str(self.adb), "-s", serial, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=20,
            check=False,
        )
        if result.returncode != 0:
            error = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(error or f"adb 截图失败，退出码 {result.returncode}")
        data = result.stdout
        width, height = png_size(data)
        stamp = datetime.now().astimezone()
        filename = f"{stamp.strftime('%Y%m%d_%H%M%S_%f')}_{scene}.png"
        directory = TEST_ROOT / f"game_{game:04d}"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / filename
        path.write_bytes(data)
        row = {
            "path": path.relative_to(TEST_ROOT).as_posix(),
            "game": game,
            "scene": scene,
            "source": "manual",
            "device": serial,
            "captured_at": stamp.isoformat(timespec="milliseconds"),
            "width": width,
            "height": height,
        }
        append_jsonl(MANIFEST, row)
        return row

    def start_capture(self) -> None:
        if self.current_game is None or self.capturing or self.stopping:
            return
        try:
            serial = self._selected_device()
            interval = int(self.interval_var.get())
            if not 2 <= interval <= 60:
                raise ValueError("截图间隔须在 2 到 60 秒之间")
        except Exception as exc:
            messagebox.showerror("无法开始采集", str(exc), parent=self.root)
            return

        game = self.current_game
        self.stop_event.clear()
        self.capturing = True
        self.stopping = False
        self.capture_error = None
        self._write_event("capture_started", game=game, device=serial, interval_seconds=interval)
        self.status_var.set(f"正在采集，每 {interval} 秒截图一次；结束对局后点击“结束采集”。")
        self._log(f"第 {game:04d} 局开始采集，间隔 {interval} 秒。")
        self._sync_buttons()
        self.capture_thread = threading.Thread(
            target=self._capture_loop, args=(serial, game, interval), daemon=True
        )
        self.capture_thread.start()

    def _capture_loop(self, serial: str, game: int, interval: int) -> None:
        scene = "opening"
        finalize = True
        try:
            while not self.stop_event.is_set():
                row = self._capture_and_save(serial, game, scene)
                self.messages.put(("captured", row))
                scene = "sample"
                if self.stop_event.wait(interval):
                    break
        except Exception as exc:
            finalize = False
            self.messages.put(("capture_error", str(exc)))

        if finalize:
            try:
                row = self._capture_and_save(serial, game, "ending")
                self.messages.put(("captured", row))
            except Exception as exc:
                self.messages.put(("capture_error", str(exc)))
        self.messages.put(("capture_finished", game))

    def end_capture(self) -> None:
        if not self.capturing or self.stopping:
            return
        self.stopping = True
        self.stop_event.set()
        self.status_var.set("正在停止采集并保存结束画面…")
        self._log("收到结束指令，正在保存最后一张截图。")
        self._sync_buttons()

    def _poll_messages(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "captured":
                    row = payload
                    self.capture_count += 1
                    self.count_var.set(f"本局截图：{self.capture_count}")
                    self.status_var.set(f"已保存：{row['path']}")
                    self._log(f"保存 {row['scene']}：{row['path']}（{row['width']}×{row['height']}）")
                elif kind == "capture_error":
                    self.capture_error = str(payload)
                    self.status_var.set(f"采集错误：{self.capture_error}")
                    self._log(f"采集错误：{self.capture_error}")
                elif kind == "capture_finished":
                    game = int(payload)
                    self._write_event("capture_ended", game=game, screenshots=self.capture_count,
                                      error=self.capture_error)
                    self.capturing = False
                    self.stopping = False
                    self.current_game = None
                    self.capture_thread = None
                    if self.capture_error:
                        self.status_var.set(f"第 {game:04d} 局采集结束但有错误：{self.capture_error}")
                    else:
                        self.status_var.set(f"第 {game:04d} 局采集已结束。可以准备下一局。")
                    self._log(f"第 {game:04d} 局结束，共保存 {self.capture_count} 张截图。")
                    self._sync_buttons()
        except queue.Empty:
            pass
        self.root.after(120, self._poll_messages)

    def _sync_buttons(self) -> None:
        has_device = bool(self.device_var.get().strip())
        self.new_game_button.configure(state="normal" if has_device and not self.capturing and not self.stopping and self.current_game is None else "disabled")
        self.start_button.configure(state="normal" if has_device and self.current_game is not None and not self.capturing and not self.stopping else "disabled")
        self.end_button.configure(state="normal" if self.capturing and not self.stopping else "disabled")

    def _on_close(self) -> None:
        if self.capturing:
            self.stop_event.set()
            self._write_event("ui_closed_during_capture", game=self.current_game)
        self.root.destroy()


def main() -> None:
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    ManualCaptureApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
