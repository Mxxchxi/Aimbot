import threading

import cv2
import numpy as np
import pytest

from offline_workbench import benchmark, center_roi, self_test, source_point


def test_workbench_regressions():
    assert self_test()


@pytest.mark.parametrize("size, roi", [
    ((1920, 1080), (800, 380, 320, 320)),
    ((641, 481), (160, 80, 320, 320)),
    ((240, 480), (0, 80, 240, 320)),
])
def test_roi(size, roi):
    assert center_roi(*size) == roi
    assert source_point(roi, 0, 0) == roi[:2]
    with pytest.raises(ValueError):
        source_point(roi, roi[2], 0)


@pytest.fixture
def video(tmp_path):
    path = str(tmp_path / "fixture.avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 480))
    assert writer.isOpened()
    try:
        for offset in range(12):
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.circle(frame, (320 + offset, 240), 30, (255, 255, 255), 2)
            writer.write(frame)
    finally:
        writer.release()
    return path


def test_benchmark_video(video, caplog):
    caplog.set_level("INFO", logger="tire.offline")
    previews = []
    report = benchmark(video, preview=lambda *args: previews.append(args))
    assert report["frames"] == 12
    assert report["source_resolution"] == (640, 480)
    assert report["roi_resolution"] == (320, 320)
    assert report["processing_fps"] > 0
    assert report["p95_latency_ms"] > 0
    assert previews[0][0].shape == (320, 320)
    assert np.any(previews[0][0])
    assert "V0.21" in caplog.text


def test_stop_and_restart(video):
    stop = threading.Event()

    def preview(*_):
        stop.set()

    report = benchmark(video, stop, preview)
    assert report["stopped"]
    assert report["frames"] == 1
    assert benchmark(video)["frames"] == 12


def test_invalid_video(tmp_path):
    with pytest.raises(ValueError, match="Cannot open"):
        benchmark(tmp_path / "missing.avi")
