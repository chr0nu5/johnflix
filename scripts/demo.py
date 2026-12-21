"""A disposable localhost screening, with generated artwork, sound, video and credentials."""

import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
WEB = "http://127.0.0.1:5178"
API = "http://127.0.0.1:8128"


def configure(work):
    # Do not inherit storage, provider, database, queue or signing credentials.
    for key in list(os.environ):
        if key not in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT"):
            del os.environ[key]
    os.environ.update(
        DJANGO_SETTINGS_MODULE="api.settings",
        DEBUG="true",
        DATABASE_URL="sqlite:///" + str(work / "demo.sqlite3"),
        SECRET_KEY=secrets.token_urlsafe(48),
        HOME=str(work),
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        BOTO_CONFIG=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        CORS_ALLOW_ALL_ORIGINS="false",
        CORS_ALLOWED_ORIGINS=WEB,
        MEDIA_CDN_BASE=API + "/sample",
        VITE_API_URL=API,
        AI_SUBTITLE_GENERATION_ENABLED="false",
        MEDIA_PIPELINE_AUTOSCAN_ENABLED="false",
        MEDIA_CONSUME_INPUTS="false",
        REDIS_URL="redis://127.0.0.1:1/0",
    )
    sys.path.insert(0, str(ROOT / "backend"))
    import django
    from django.conf import settings

    settings.DEMO_MODE = True
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    django.setup()


def seed(work):
    from django.contrib.auth.models import User
    from django.conf.urls.static import static
    from django.core.management import call_command
    from PIL import Image, ImageDraw, ImageFont
    from api.urls import urlpatterns
    from core.models import Content, Media, Season, Episode, Genre, Movie, Subtitle, AISubtitleTrack

    assets = work / "media"
    assets.mkdir()
    urlpatterns += static("/sample/", document_root=assets)
    call_command("migrate", interactive=False, verbosity=0)
    creds = work / "login.txt"
    with creds.open("x") as out:
        for name, staff in [("curator", True), ("guest", False)]:
            password = secrets.token_urlsafe(14)
            User.objects.create_user(username=name, password=password, is_staff=staff, is_superuser=staff)
            out.write(f"{name} = {password}\n")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=640x360:r=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=44100",
            "-t",
            "12",
            "-af",
            "volume=0.08",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(assets / "signal.mp4"),
        ],
        check=True,
    )
    (assets / "words.vtt").write_text("WEBVTT\n\n00:00:01.000 --> 00:00:05.000\nDepois da chuva.\n")
    sub = Subtitle.objects.create(language="pt", label="Português", vtt="words.vtt")
    attrs = dict(duration=12, media="signal.mp4", width=640, height=360, frames=288, subtitle=sub)
    titles = [
        "Mirante",
        "Vertigem",
        "Satélite",
        "Ensaio",
        "Maré",
        "Partida",
        "Carta",
        "Passagem",
        "Lunar",
        "Névoa",
        "Sul",
        "Brisa",
    ]
    for i, title in enumerate(titles):
        for role, (w, h) in [("poster", (500, 750)), ("sky", (1400, 720))]:
            img = Image.new("RGB", (w, h), "#100f16")
            pen = ImageDraw.Draw(img)
            x, y = int(w * (0.5 if role == "poster" else 0.71)), 258 + 30 * (i % 5)
            for r in range(326, 0, -3):
                pen.ellipse(
                    (x - r, y - r, x + r, y + r), fill=(max(17, 245 - r), 28 + i * 9, 55 + 14 * (i % 8))
                )
            for n in range(24):
                y2 = 408 + n * 13
                pen.rectangle((0, y2, w, y2 + n), fill="#100f16")
            if role == "poster":
                pen.text((34, 635), title, fill="#ffebcd", font=ImageFont.load_default(size=60))
            img.save(assets / f"{role}{i}.jpg")
        genre, _ = Genre.objects.get_or_create(name=["Romance", "Thriller", "Fantasy", "Adventure"][i % 4])
        film = Movie.objects.create(
            title=title,
            hidden=i == 11,
            cover=f"poster{i}.jpg",
            backdrop=f"sky{i}.jpg",
            tmdb_rating=8.3 - i / 10,
            tmdb_votes=42 + i,
            description="Sinal de teste • 12 s",
            **attrs,
        )
        film.genre.add(genre)
        if not film.hidden:
            AISubtitleTrack.objects.create(
                content_type="movie",
                movie=film,
                content_hash=film.hash,
                status="completed",
                cues=[dict(start=1, end=5, text="Depois da chuva.")],
            )
    library = Content.objects.create(name="Séries")
    series = Media.objects.create(name="Estação", content=library, cover="poster3.jpg", backdrop="sky3.jpg")
    season = Season.objects.create(title="Temporada 1", number=1, media=series)
    for n in [1, 2]:
        Episode.objects.create(title=f"O encontro {n}", season=season, number=n, cover="sky2.jpg", **attrs)
    call_command("index_dialogue")
    print(f"JohnFLIX {WEB} • disposable accounts in {creds}", flush=True)


def main():
    if not all(shutil.which(exe) for exe in ("node", "ffmpeg")):
        sys.exit("Please install Node.js and FFmpeg with libx264.")
    os.umask(0o077)
    with TemporaryDirectory(prefix="johnflix-demo-") as folder:
        work = Path(folder)
        configure(work)
        seed(work)
        from django.core.management import call_command

        web = subprocess.Popen(
            [
                "node",
                "node_modules/vite/bin/vite.js",
                "--host",
                "127.0.0.1",
                "--port",
                "5178",
                "--strictPort",
            ],
            cwd=ROOT / "frontend",
        )
        try:
            call_command("runserver", "127.0.0.1:8128", use_reloader=False)
        finally:
            web.terminate()
            web.wait()


if __name__ == "__main__":
    main()
