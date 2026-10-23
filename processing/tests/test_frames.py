import cv2
import numpy as np
import pytest

from aerobloom_processing import frames


def write_video(path, images, fps=10):
    h, w = images[0].shape[:2]
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for img in images:
        out.write(img)
    out.release()


def textured(seed):
    rng = np.random.default_rng(seed)
    return cv2.resize(rng.integers(0, 255, (60, 80, 3), dtype=np.uint8), (320, 240), interpolation=cv2.INTER_NEAREST)


def test_hovering_video_is_deduplicated(tmp_path):
    path = tmp_path / "hover.mp4"
    write_video(path, [textured(0)] * 40)  # 4 s of the same view
    assert len(list(frames.video_frames(path, interval=1.0))) == 1


def test_moving_video_keeps_one_frame_per_interval(tmp_path):
    path = tmp_path / "move.mp4"
    write_video(path, [textured(i // 10) for i in range(40)])  # new view every second
    got = list(frames.video_frames(path, interval=1.0))
    assert len(got) == 4
    assert [int(f.time_s) for f in got] == [0, 1, 2, 3]


def test_blurry_frames_are_dropped(tmp_path):
    path = tmp_path / "blur.mp4"
    write_video(path, [cv2.GaussianBlur(textured(i // 10), (0, 0), 12) for i in range(20)])
    assert list(frames.video_frames(path, interval=1.0)) == []


def test_folders_are_expanded(tmp_path):
    cv2.imwrite(str(tmp_path / "b.jpg"), textured(1))
    cv2.imwrite(str(tmp_path / "a.png"), textured(2))
    (tmp_path / "notes.txt").write_text("x")
    assert [p.name for p in frames.expand([tmp_path])] == ["a.png", "b.jpg"]


def test_unknown_file_type_is_an_error(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("x")
    with pytest.raises(ValueError):
        frames.expand([f])
