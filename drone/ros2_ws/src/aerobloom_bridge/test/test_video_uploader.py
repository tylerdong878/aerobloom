import json

import requests

from aerobloom_bridge.video_uploader import Uploads


class Response:
    def __init__(self, status, body):
        self.status_code, self.body = status, body
        self.text = json.dumps(body)

    def json(self):
        return self.body


def recorded(media, plant="plant_1", name="20261109-120000", photos=2, flat=False):
    """A recording as video_recorder writes it: <plant>/<time>/{video.mp4, photo_<n>.jpg,
    inspection.json}, or with flat, the older <plant>/<time>{.mp4,_<n>.jpg,.json}."""
    folder = media / plant if flat else media / plant / name
    folder.mkdir(parents=True, exist_ok=True)
    video, photo = (f"{name}.mp4", f"{name}_{{}}.jpg") if flat else ("video.mp4", "photo_{}.jpg")
    (folder / video).write_bytes(b"\x00" * 100)
    for n in range(1, photos + 1):
        (folder / photo.format(n)).write_bytes(b"\xff\xd8" + b"\x00" * 50)
    sidecar = folder / (f"{name}.json" if flat else "inspection.json")
    sidecar.write_text(json.dumps({
        "plant_id": plant, "video": video, "duration_s": 21.0, "status": "recorded",
        "photos": [{"file": photo.format(n), "taken_at": f"2026-11-09T12:00:0{n}-05:00"}
                   for n in range(1, photos + 1)]}))
    return sidecar


def make(media, answers, beds=None):
    calls, logs = [], []
    beds = {"plant_1": 3} if beds is None else beds

    def post(url, files, data, headers, timeout):
        assert headers == {"Authorization": "Bearer abd_test"}, "sends the device token"
        calls.append((url, files["image"][0], data))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    uploads = Uploads(media, "http://backend:8000/", beds.get,
                      lambda text, level: logs.append((level, text)), token="abd_test",
                      post=post)
    return uploads, calls, logs


def test_uploads_each_photo_and_marks_sidecar(tmp_path):
    sidecar = recorded(tmp_path)
    uploads, calls, _ = make(tmp_path, [Response(201, {"id": 7}), Response(201, {"id": 8})])
    assert uploads.run_once(now=0) == [sidecar]
    assert [(url, name) for url, name, _ in calls] == [
        ("http://backend:8000/api/beds/3/inspections", "photo_1.jpg"),
        ("http://backend:8000/api/beds/3/inspections", "photo_2.jpg")]
    assert calls[0][2]["taken_at"] == "2026-11-09T12:00:01-05:00"
    saved = json.loads(sidecar.with_name("upload.json").read_text())
    assert saved["status"] == "uploaded" and saved["upload"]["inspection_ids"] == [7, 8]
    assert json.loads(sidecar.read_text())["status"] == "recorded", "the recorder's file is left alone"
    assert sidecar.with_name("video.mp4").exists(), "local video is kept"
    assert uploads.run_once(now=100) == [] and len(calls) == 2, "not uploaded twice"


def test_retries_with_backoff_without_resending_accepted_photos(tmp_path):
    sidecar = recorded(tmp_path)
    uploads, calls, logs = make(tmp_path, [
        Response(201, {"id": 1}), requests.ConnectionError(), requests.ConnectionError(),
        Response(500, {"detail": "boom"}), Response(201, {"id": 2})])
    assert uploads.run_once(now=0) == []
    assert json.loads(sidecar.with_name("upload.json").read_text())["photos"] == {
        "photo_1.jpg": {"inspection_id": 1}}
    assert uploads.run_once(now=5) == [] and len(calls) == 2, "waits before retrying"
    assert uploads.run_once(now=10) == [] and len(calls) == 3
    assert uploads.run_once(now=29) == [] and len(calls) == 3, "waits longer the second time"
    assert uploads.run_once(now=30) == [] and len(calls) == 4
    assert uploads.run_once(now=70) == [sidecar]
    assert [name for _, name, _ in calls].count("photo_1.jpg") == 1
    saved = json.loads(sidecar.with_name("upload.json").read_text())
    assert saved["status"] == "uploaded" and saved["upload"]["inspection_ids"] == [1, 2]
    assert [level for level, _ in logs].count("warn") == 2, "one warning per distinct problem"


def test_photo_without_plants_is_skipped_not_retried(tmp_path):
    sidecar = recorded(tmp_path)
    uploads, calls, _ = make(tmp_path, [Response(422, {"detail": "No plants found"}),
                                        Response(201, {"id": 4})])
    assert uploads.run_once(now=0) == [sidecar]
    saved = json.loads(sidecar.with_name("upload.json").read_text())
    assert saved["photos"]["photo_1.jpg"]["skipped"] == "No plants found"
    assert saved["upload"]["inspection_ids"] == [4]


def test_plant_without_bed_is_skipped(tmp_path):
    sidecar = recorded(tmp_path, plant="plant_2")
    uploads, calls, logs = make(tmp_path, [])
    assert uploads.run_once(now=0) == []
    assert calls == [] and "no bed_id" in logs[0][1]
    assert json.loads(sidecar.read_text())["status"] == "recorded"


def test_video_without_photos_is_done_locally(tmp_path):
    sidecar = recorded(tmp_path, plant="plant_2", photos=0)
    uploads, calls, _ = make(tmp_path, [])
    assert uploads.run_once(now=0) == [sidecar] and calls == []


def test_still_uploads_recordings_in_the_older_flat_layout(tmp_path):
    sidecar = recorded(tmp_path, flat=True)
    uploads, calls, _ = make(tmp_path, [Response(201, {"id": 1}), Response(201, {"id": 2})])
    assert uploads.run_once(now=0) == [sidecar] and len(calls) == 2
    saved = json.loads(sidecar.read_text())
    assert saved["status"] == "uploaded" and saved["photos"][1]["inspection_id"] == 2
    assert uploads.run_once(now=100) == [], "not uploaded twice"


def test_live_sends_each_photo_while_still_recording(tmp_path):
    sidecar = recorded(tmp_path, photos=1)
    data = json.loads(sidecar.read_text())
    sidecar.write_text(json.dumps({**data, "status": "recording"}))
    uploads, calls, _ = make(tmp_path, [Response(201, {"id": 1}), Response(201, {"id": 2})])
    uploads.live = True
    assert uploads.run_once(now=0) == [] and len(calls) == 1, "sent before the recording ends"
    assert uploads.run_once(now=1) == [] and len(calls) == 1, "nothing new to send"
    (sidecar.parent / "photo_2.jpg").write_bytes(b"\xff\xd8")
    data["photos"].append({"file": "photo_2.jpg", "taken_at": "2026-11-09T12:00:02-05:00"})
    sidecar.write_text(json.dumps({**data, "status": "recorded"}))
    assert uploads.run_once(now=2) == [sidecar]
    assert [name for _, name, _ in calls] == ["photo_1.jpg", "photo_2.jpg"]
    assert uploads.finished_[sidecar]["inspection_ids"] == [1, 2]


def test_not_live_waits_for_the_recording_to_end(tmp_path):
    sidecar = recorded(tmp_path, photos=1)
    sidecar.write_text(json.dumps({**json.loads(sidecar.read_text()), "status": "recording"}))
    uploads, calls, _ = make(tmp_path, [])
    assert uploads.run_once(now=0) == [] and calls == []


def test_ignores_uploaded_and_broken_sidecars(tmp_path):
    recorded(tmp_path)
    (tmp_path / "plant_1" / "20261109-120000" / "inspection.json").write_text(
        json.dumps({"plant_id": "plant_1", "status": "uploaded"}))
    (tmp_path / "plant_1" / "junk.json").write_text("{not json")
    uploads, calls, _ = make(tmp_path, [])
    assert uploads.pending() == [] and uploads.run_once(now=0) == [] and calls == []


def test_node_logs_any_severity_in_turn():
    # rclpy raises when one call site changes severity, which killed the upload thread
    from rclpy.logging import get_logger

    from aerobloom_bridge.video_uploader import VideoUploader

    logger = get_logger("test_video_uploader")

    class Node:  # one logger for the node's life, like rclpy's, so call sites are remembered
        def get_logger(self):
            return logger

    for level in ("info", "warn", "info", "error", "warn"):
        VideoUploader.log(Node(), f"a {level} message", level)
