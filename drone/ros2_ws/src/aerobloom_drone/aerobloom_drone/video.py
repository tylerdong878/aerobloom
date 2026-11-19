"""Writing the camera feed to MP4, for keyboard_teleop and video_recorder. No ROS here."""
import queue
import threading
from fractions import Fraction

import av

MS = Fraction(1, 1000)


class VideoWriter:
    """H.264 MP4 (libx264, yuv420p, index up front so it streams in a browser), encoded on
    a background thread so callbacks never wait for the encoder.

    Each frame is stamped with the time it was captured, so playback runs at real speed
    even when the Tello's WiFi stream stutters; frames are never repeated to pad gaps.
    """

    def __init__(self, path, width, height, crf=20, preset="veryfast", backlog=90):
        self.size = (width, height)
        self.out = av.open(str(path), "w", options={"movflags": "+faststart"})
        self.stream = self.out.add_stream("libx264", rate=30)
        self.stream.width, self.stream.height, self.stream.pix_fmt = width, height, "yuv420p"
        self.stream.codec_context.time_base = MS
        self.stream.time_base = MS
        self.stream.options = {"crf": str(crf), "preset": preset}
        self.frames = queue.Queue(maxsize=backlog)
        self.first, self.last_pts = None, -1
        self.written, self.dropped = 0, 0
        self.error = None
        self.thread = threading.Thread(target=self._encode, daemon=True)
        self.thread.start()

    def _encode(self):
        try:
            while (item := self.frames.get()) is not None:
                frame = av.VideoFrame.from_ndarray(item[0], format="bgr24")
                frame.pts, frame.time_base = item[1], MS
                for packet in self.stream.encode(frame):
                    self.out.mux(packet)
            for packet in self.stream.encode():
                self.out.mux(packet)
        except Exception as e:
            self.error = str(e)
        finally:
            self.out.close()

    def write(self, bgr, t):
        """Add a BGR frame of this writer's size, captured at t seconds (any clock)."""
        if self.first is None:
            self.first = t
        pts = round((t - self.first) * 1000)
        if pts <= self.last_pts or not self.thread.is_alive():
            self.dropped += 1
            return
        try:
            self.frames.put_nowait((bgr, pts))
        except queue.Full:
            self.dropped += 1
            return
        self.last_pts = pts
        self.written += 1

    def duration(self):
        return max(0, self.last_pts) / 1000.0

    def close(self):
        """Finish the file. Returns an error message, or None if it was written fine."""
        try:
            self.frames.put(None, timeout=5)
        except queue.Full:
            pass
        self.thread.join(timeout=30)
        return self.error
