# Manual test screenshot collection

Run `run_manual_capture_ui.bat` on Windows. Connect the phone over USB, approve
the Android USB debugging prompt, and select the device shown by ADB.

## Per-game workflow

1. Click **开始新局** before starting a new match. This creates the next
   `test/game_XXXX` directory without touching the phone.
2. After the cards are dealt, click **开始采集**. The UI saves an immediate
   `opening` screenshot, then saves a `sample` PNG at the selected interval
   (8 seconds by default).
3. After the match ends, click **结束采集**. The UI stops the timer and saves
   one final `ending` screenshot.

All manual screenshots are saved as PNGs in `test/game_XXXX/`. Their metadata
is appended to `test/captures.jsonl`; button and error events go to
`test/events.jsonl`. The interval can be changed in the UI from 2 to 60 seconds.

Previously collected automated samples are stored under `train/`, with their
own `captures.jsonl` and `events.jsonl`. The automated collector writes only to
`train/`; manual samples are kept separate in `test/`.
