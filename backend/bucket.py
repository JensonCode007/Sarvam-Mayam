"""Finished videos in a private Cloudflare R2 bucket, through the Worker in cloudflare/worker.js.

To let anyone watch a video, for example on the landing page:
python -m backend.bucket <folder of the video> <public name>
"""
import hashlib
import hmac
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

from .config import setting

FILES = ("video.mp4", "poster.jpg")


def configured():
    return bool(setting("R2_URL") and setting("R2_SECRET"))


def link(method, path, seconds=600, save=""):
    """A link that works for one method and one file until it expires. With save, browsers download it under that name."""
    until = str(int(time.time()) + seconds)
    text = "\n".join([method, path, until, save])
    sign = hmac.new(setting("R2_SECRET").encode(), text.encode(), hashlib.sha256).hexdigest()
    return f"{setting('R2_URL').rstrip('/')}{path}?" + urlencode(
        dict(until=until, sign=sign) | (dict(save=save) if save else {}))


def check(response):
    """Raise without the link in the message, because the link gives access to the file."""
    if response.status_code >= 400:
        raise OSError(f"R2 returned {response.status_code}")


def save(folder, uid):
    """Upload the finished files. Uploading again replaces them."""
    for name in FILES:
        if (folder / name).is_file():
            with (folder / name).open("rb") as file:
                check(requests.put(link("PUT", f"/videos/{uid}/{name}"), data=file, timeout=(10, 120)))


def delete(uid):
    for name in FILES:
        check(requests.delete(link("DELETE", f"/videos/{uid}/{name}"), timeout=(10, 30)))


def publish(folder, name):
    """Copy a video and its poster to where anyone can watch them. Publishing again replaces them."""
    if not re.fullmatch(r"[a-z0-9-]{1,60}", name):
        raise ValueError("Use small letters, digits and hyphens for the public name")
    for source in FILES:
        path = f"/public/{name}{Path(source).suffix}"
        with (folder / source).open("rb") as file:
            check(requests.put(link("PUT", path), data=file, timeout=(10, 120)))
        print(setting("R2_URL").rstrip("/") + path)


if __name__ == "__main__":
    if len(sys.argv) != 3 or not configured():
        sys.exit("Usage: python -m backend.bucket <folder of the video> <public name>, with R2_URL and R2_SECRET set")
    publish(Path(sys.argv[1]), sys.argv[2])
