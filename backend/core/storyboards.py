"""Generate one 5 by 4 sheet per local video, before the importer removes it."""
from io import BytesIO
from pathlib import Path
from subprocess import run
from time import monotonic
from tempfile import TemporaryDirectory

from PIL import Image

WIDTH, HEIGHT = 208, 117
COLUMNS, ROWS = 5, 4


def create_storyboard(source, duration, upload):
    if not duration or duration <= 0 or not Path(source).is_file():
        return None
    sheet = Image.new("RGB", (WIDTH * COLUMNS, HEIGHT * ROWS))
    deadline = monotonic() + 60
    for index in range(COLUMNS * ROWS):
        timestamp = duration * (index + 0.5) / (COLUMNS * ROWS)
        frame = run([
            "ffmpeg", "-nostdin", "-v", "error", "-ss", str(timestamp),
            "-threads", "2", "-protocol_whitelist", "file,pipe", "-i", str(source),
            "-frames:v", "1", "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT}:exact=1,format=yuvj444p",
            "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"
        ], check=True, capture_output=True, timeout=max(0.1, min(10, deadline - monotonic())))
        with Image.open(BytesIO(frame.stdout)) as tile:
            sheet.paste(tile, (index % COLUMNS * WIDTH, index // COLUMNS * HEIGHT))
    with TemporaryDirectory() as directory:
        path = str(Path(directory) / "storyboard.jpg")
        sheet.save(path, "JPEG", quality=83, optimize=True)
        return upload(path, delete=False)
