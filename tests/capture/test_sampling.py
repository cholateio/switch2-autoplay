"""Stills of a video file at a fixed pace."""

import cv2
import numpy as np
import pytest

from autoplay.core.capture.base import CaptureError
from autoplay.core.capture.sampling import sample_video

FPS = 10


def write_video(path, seconds: float, size=(64, 48)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, size)
    for index in range(round(seconds * FPS)):
        # Brighter by the second, so a picture tells its time.
        writer.write(np.full((size[1], size[0], 3), 20 * (index // FPS), np.uint8))
    writer.release()
    return path


def brightness(picture) -> float:
    img = cv2.imdecode(np.frombuffer(picture.jpeg, np.uint8), cv2.IMREAD_COLOR)
    return float(img.mean())


def test_one_picture_per_step_from_the_first_frame_on(tmp_path):
    pictures = sample_video(write_video(tmp_path / "v.avi", 5), every_s=2.0)
    assert [p.seconds for p in pictures] == pytest.approx([0.0, 2.0, 4.0])
    assert [round(brightness(p) / 20) for p in pictures] == [0, 2, 4]


def test_a_wide_picture_is_scaled_down_and_a_narrow_one_left(tmp_path):
    video = write_video(tmp_path / "v.avi", 1)

    def shape(**kwargs):
        (picture,) = sample_video(video, every_s=5, **kwargs)
        return cv2.imdecode(np.frombuffer(picture.jpeg, np.uint8), 1).shape[:2]

    assert shape(width=32) == (24, 32)
    assert shape(width=960) == (48, 64)
    assert shape(width=960, crop=(4, 8, 40, 20)) == (20, 40)


def test_a_crop_outside_the_picture_is_refused(tmp_path):
    video = write_video(tmp_path / "v.avi", 1)
    with pytest.raises(CaptureError, match="does not fit a 64x48"):
        sample_video(video, crop=(40, 0, 40, 20))


def test_a_video_longer_than_the_limit_is_refused(tmp_path):
    video = write_video(tmp_path / "v.avi", 5)
    assert len(sample_video(video, every_s=1.0, limit=5)) == 5
    with pytest.raises(CaptureError, match="more than 4 pictures"):
        sample_video(video, every_s=1.0, limit=4)


def test_a_missing_file_is_a_capture_error(tmp_path):
    with pytest.raises(CaptureError, match="not found"):
        sample_video(tmp_path / "none.mp4")
