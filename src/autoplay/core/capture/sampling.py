from dataclasses import dataclass
from pathlib import Path

import cv2

from autoplay.core.capture.base import CaptureError
from autoplay.core.capture.offline import VideoFileSource


@dataclass(frozen=True)
class Picture:
    """One still of a video: its media time and a JPEG of it."""

    seconds: float
    jpeg: bytes


def sample_video(
    path: Path,
    *,
    every_s: float = 2.0,
    width: int = 960,
    crop: tuple[int, int, int, int] | None = None,
    quality: int = 80,
    limit: int = 400,
) -> list[Picture]:
    """One picture per `every_s` seconds of a video file, from its first frame
    on. `crop` is (x, y, width, height) in the video's own pixels and is cut
    out first; a picture wider than `width` is scaled down to it. Raises
    CaptureError for a file that cannot be read, a crop outside the picture,
    or a video that would give more than `limit` pictures."""
    if every_s <= 0 or width <= 0 or limit <= 0:
        raise ValueError("every_s, width and limit must be above zero")
    source = VideoFileSource(Path(path))
    source.start()
    pictures: list[Picture] = []
    try:
        seq = 0
        while (frame := source.wait_next(seq, 0.0)) is not None:
            seq = frame.seq
            if frame.ts + 1e-6 < len(pictures) * every_s:
                continue
            if len(pictures) == limit:
                raise CaptureError(
                    f"{path}: more than {limit} pictures at one per {every_s:g} s; "
                    "sample less often or cut the video"
                )
            img = frame.bgr
            if crop is not None:
                x, y, w, h = crop
                high, wide = img.shape[:2]
                if min(x, y) < 0 or w <= 0 or h <= 0 or x + w > wide or y + h > high:
                    raise CaptureError(
                        f"{path}: the crop {crop} does not fit a {wide}x{high} picture"
                    )
                img = img[y : y + h, x : x + w]
            high, wide = img.shape[:2]
            if wide > width:
                size = (width, max(1, round(high * width / wide)))
                img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
            ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if not ok:
                raise CaptureError(f"{path}: cannot encode a picture")
            pictures.append(Picture(seconds=frame.ts, jpeg=data.tobytes()))
    finally:
        source.close()
    if not pictures:
        raise CaptureError(f"{path}: the video holds no frame")
    return pictures
