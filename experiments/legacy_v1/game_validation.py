"""Drive the real Tiamat client and collect local video evidence."""

import json
import time

import av
import cv2
import numpy as np

from stream_client import connect_tls, send_input, verify_rejected


def validate(video_address, input_address, token, output, play_seconds, show, app_kind):
    verify_rejected(video_address, input_address)
    events = []
    intervals = []
    pts = []
    snapshots = {}
    latencies = []
    counts = 0
    first = start = previous = None
    awaiting = None
    img = None
    launch_clicked = False
    viewer = None
    if show:
        import tkinter
        from PIL import Image, ImageTk

        viewer = tkinter.Tk()
        viewer.title("VICE//NULL DX12 Game Validation")
        canvas = tkinter.Label(viewer)
        canvas.pack()
        viewer.protocol("WM_DELETE_WINDOW", viewer.quit)

    def mark(name, now, image):
        if not cv2.imwrite(str(output / (name + ".png")), image):
            raise RuntimeError(f"Could not save {name}")
        snapshots[name] = {"seconds": round(now - start, 3), "frame": counts}

    def send(control, name, **fields):
        send_input(control, fields)
        events.append({"name": name, "seconds": time.monotonic() - start, "event": fields})

    def difference(a, b):
        return float(np.abs(a.astype(np.int16) - b).mean())

    # Time offsets are relative to the start of the measured live session.
    schedule = [(1, "movement_start", {"type": "key_down", "key": "w"}),
                (4, "movement_end", {"type": "key_up", "key": "w"}),
                (6, "camera", {"type": "mouse_relative", "dx": 215, "dy": 14}),
                (8, "resize_small", {"type": "resize_game", "width": 800, "height": 450}),
                (10, "resize_restore", {"type": "resize_game", "width": 960, "height": 540})]
    if app_kind == "newguy":
        schedule[:2] = [(1, "movement_start", {"type": "key_down", "key": "d"}),
                        (4, "movement_end", {"type": "key_up", "key": "d"})]
        schedule += [(1.15, "charge_jump", {"type": "mouse_down", "btn": 1}),
                     (2.05, "jump_release", {"type": "mouse_up", "btn": 1}),
                     (2.30, "jump_key", {"type": "key_press", "key": "space"})]
    for at in range(12, play_seconds - 4, 12):
        key = ("w", "a", "s", "d")[at // 12 % 4]
        schedule.extend(((at, f"hold_{at}", {"type": "key_down", "key": key}),
                         (at + 2, f"release_{at}", {"type": "key_up", "key": key}),
                         (at + 4, f"look_{at}", {"type": "mouse_relative", "dx": (-1 if at % 24 else 1) * 95, "dy": 0})))
        if app_kind == "newguy":
            schedule.extend(((at + 0.2, f"charge_{at}", {"type": "mouse_down", "btn": 1}),
                             (at + 0.9, f"jump_{at}", {"type": "mouse_up", "btn": 1}),
                             (at + 1.1, f"space_{at}", {"type": "key_press", "key": "space"})))
    if play_seconds > 90 and app_kind.startswith("tiamat"):
        schedule.extend([(120.5, "scene_far", {"type": "key_press", "key": "F8"}),
                         (156.5, "scene_home", {"type": "key_press", "key": "F7"})])
    for at in (play_seconds + 0.5, play_seconds + 3.5, play_seconds + 6.5):
        schedule.extend(((at, "latency_open", {"type": "key_press", "key": "Escape"}),
                         (at + 1.4, "latency_close", {"type": "key_press", "key": "Escape"})))
    schedule.sort(key=lambda entry: entry[0])
    idx = 0
    try:
        with connect_tls(*video_address, token) as video, connect_tls(*input_address, token) as control:
            video.settimeout(105)
            with video.makefile("rb", buffering=0) as pipe, av.open(pipe, format="mpegts", options={
                "fflags": "nobuffer", "flags": "low_delay", "probesize": "32768", "analyzeduration": "1000000",
            }) as container:
                for frame in container.decode(video=0):
                    now = time.monotonic()
                    img = frame.to_ndarray(format="bgr24")
                    if viewer and (start is None or counts % 2 == 0):
                        picture = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)))
                        canvas.configure(image=picture)
                        viewer.update()
                    if first is None:
                        first = now
                        send_input(control, {"type": "resize_game", "width": 960, "height": 540})
                        cv2.imwrite(str(output / "first.png"), img)
                    if start is None:
                        if app_kind == "newguy" and not launch_clicked and now - first >= 6:
                            cv2.imwrite(str(output / "main_menu.png"), img)
                            send_input(control, {"type": "game_click", "x": 500, "y": 402})
                            launch_clicked = True
                        if now - first < (16 if app_kind == "newguy" else 9):
                            continue
                        start = now
                        mark("world_start", now, img)
                    elapsed = now - start
                    if elapsed <= play_seconds:
                        counts += 1
                        if previous is not None:
                            intervals.append(now - previous)
                        previous = now
                        if frame.pts is not None and frame.time_base:
                            pts.append(float(frame.pts * frame.time_base))
                    swatch = img[115:425:6, 245:715:6]
                    if awaiting:
                        sent, before = awaiting
                        if difference(swatch, before) >= 13:
                            latencies.append(round((now - sent) * 1000, 1))
                            mark(f"latency_visible_{len(latencies)}", now, img)
                            awaiting = None
                        elif now - sent > 1.2:
                            awaiting = None

                    while idx < len(schedule) and elapsed >= schedule[idx][0]:
                        _, name, fields = schedule[idx]
                        if name in ("movement_start", "camera", "resize_small", "resize_restore", "scene_far", "scene_home"):
                            mark(f"before_{name}", now, img)
                        if name == "latency_open":
                            awaiting = (time.monotonic(), swatch.copy())
                        send(control, name, **fields)
                        idx += 1
                    for at, label in ((4.7, "after_movement"), (7.5, "after_camera"),
                                      (9.5, "after_resize_small"), (11.5, "after_resize_restore"),
                                      (128, "after_scene_far"), (167, "after_scene_home"),
                                      (play_seconds - 0.5, "world_end")):
                        if elapsed >= at and label not in snapshots:
                            mark(label, now, img)
                    if elapsed >= play_seconds + 9:
                        break
    finally:
        if viewer:
            viewer.destroy()
        measured = (previous - start) if previous is not None else 0
        pts_gaps = [b - a for a, b in zip(pts, pts[1:])]
        result = {"requested_seconds": play_seconds, "measured_seconds": measured, "decoded_frames": counts,
                  "decoded_fps": (counts - 1) / measured if measured else 0,
                  "longest_decode_gap_ms": max(intervals, default=0) * 1000,
                  "decode_gaps_over_100ms": sum(delta > 0.1 for delta in intervals),
                  "missing_30fps_pts_slots": sum(max(0, round(delta * 30) - 1) for delta in pts_gaps),
                  "pause_input_to_decoded_change_ms": latencies, "snapshots": snapshots, "events": events}
        (output / "game-results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("GAME_CHECK", {key: value for key, value in result.items() if key not in ("events", "snapshots")}, flush=True)
    if measured < play_seconds - 1:
        raise RuntimeError("The game stream ended before the requested gameplay interval")
