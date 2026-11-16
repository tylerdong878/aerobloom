import av
import numpy as np

from aerobloom_drone.video import VideoWriter


def frame(i):
    img = np.zeros((240, 320, 3), np.uint8)
    img[:, : (i * 7) % 320] = 255
    return img


def test_real_timing_with_stalls(tmp_path):
    path = tmp_path / "v.mp4"
    writer = VideoWriter(path, 320, 240)
    t = 100.0
    for i in range(50):
        writer.write(frame(i), t)
        t += 0.5 if i % 10 == 9 else 1 / 30  # the WiFi stream stalls now and then
    assert writer.close() is None
    assert writer.written == 50 and writer.dropped == 0

    with av.open(str(path)) as c:
        v = c.streams.video[0]
        assert v.codec_context.name == "h264"
        assert v.codec_context.pix_fmt == "yuv420p"
        assert sum(1 for _ in c.decode(v)) == 50
        expected = t - 100.0 - (0.5 if 49 % 10 == 9 else 1 / 30)
        assert abs(c.duration / 1e6 - expected) < 0.1
    data = path.read_bytes()
    assert data.find(b"moov") < data.find(b"mdat"), "index must come first to stream"


def test_out_of_order_frames_dropped(tmp_path):
    writer = VideoWriter(tmp_path / "v.mp4", 320, 240)
    writer.write(frame(0), 1.0)
    writer.write(frame(1), 1.1)
    writer.write(frame(2), 1.05)  # older than the last one
    writer.write(frame(3), 1.1)   # same time
    assert writer.close() is None
    assert writer.written == 2 and writer.dropped == 2
