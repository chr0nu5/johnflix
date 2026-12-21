import os
import subprocess
import uuid

import boto3
import magic


class ProgressPercentage(object):
    """S3 upload callback.

    Chunk progress is intentionally not written to stdout. The pipeline
    runs under Celery with universal newlines, and a carriage-return bar
    was logged once per chunk (hundreds of megabytes per import).
    """

    def __init__(self, filename):
        self._filename = filename

    def __call__(self, bytes_amount):
        return


class Helper:
    def __init__(self):
        self.s3 = boto3.client(
            "s3",
            endpoint_url="https://{}".format(os.environ.get("S3_BUCKET_URL")),
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
        )
        self.bucket = os.environ.get("S3_BUCKET")
        self.base_url = "https://{}/{}".format(
            os.environ.get("S3_BUCKET_URL"), self.bucket
        )

    @staticmethod
    def get_file_path(instance, filename):
        # Static so upload_to serializes stably in migrations
        # (a bound method never compares equal across processes).
        ext = filename.split(".")[-1]
        filename = "%s.%s" % (uuid.uuid4(), ext)
        # Return relative path (not absolute) to avoid Django path traversal detection
        # Django will prepend MEDIA_ROOT automatically
        return os.path.join("tmp", filename)

    def upload_file(self, path, delete=True):
        # Generate UUID filename to avoid conflicts and normalize names
        original_filename = os.path.basename(path)
        ext = original_filename.split(".")[-1]
        uuid_filename = f"{uuid.uuid4()}.{ext}"
        file_name = uuid_filename

        if ext not in [
            "mp4",
            "m4v",
            "m4a",
            "mp3",
            "aac",
            "ogg",
            "opus",
            "wav",
            "flac",
            "jpg",
            "jpeg",
            "png",
            "vtt",
            "m3u8",
            "webp",
            "gif",
            "MP4",
            "M4V",
            "M4A",
            "MP3",
            "AAC",
            "OGG",
            "OPUS",
            "WAV",
            "FLAC",
            "JPG",
            "JPEG",
            "PNG",
            "VTT",
            "M3U8",
            "WEBP",
            "GIF",
        ]:
            # Generate UUID for converted file too
            output = "/app/tmp/{}.mp4".format(uuid.uuid4())
            process = subprocess.Popen(
                "ffmpeg -i {} -codec copy -map 0 {}".format(path, output),
                shell=True,
                stdout=subprocess.PIPE,
            )
            process.wait()

            if process.returncode == 0:
                os.remove(path)
                path = output
                # Keep UUID filename after conversion
                ext = "mp4"
                file_name = f"{uuid.uuid4()}.{ext}"
            else:
                if delete:
                    os.remove(path)
                return None

        try:
            if ext.lower() == "m3u8":
                # libmagic reports m3u8 playlists as text/plain
                mime = "application/vnd.apple.mpegurl"
            else:
                mime = magic.Magic(mime=True)
                mime = mime.from_file(path)
            self.s3.upload_file(
                path,
                self.bucket,
                file_name,
                ExtraArgs={"ContentType": mime},
                Callback=ProgressPercentage(path),
            )
            if delete:
                os.remove(path)
            return file_name
        except Exception as e:
            print(e)
            return None

        return None

    def delete_file(self, obj):
        self.s3.delete_object(Bucket=self.bucket, Key=obj)

    def create_presigned_url(self, object, expiration=60):
        if not object:
            return None
        return "{}{}".format(self.base_url, object)

    def extract_frame(self, movie, frame):
        from moviepy import VideoFileClip

        clip = VideoFileClip(movie)
        name = "{}.png".format(uuid.uuid4())
        imgpath = "/app/tmp/{}".format(name)
        clip.save_frame(imgpath, frame)
        return name

    def resize_image(self, image, w, crop=0):
        # No resize/crop needed - CSS handles image sizing
        return image
