"""Publish only explicitly marked announcements from configured Discord channels."""

import datetime as dt
import json
import http.client
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

API = "https://discord.com/api/v10"
CHANNELS = {
    "NEWS_CHANNEL_ID": "news",
    "NOTICE_CHANNEL_ID": "notice",
    "EVENT_CHANNEL_ID": "event",
    "UPDATE_CHANNEL_ID": "update",
    "MAINTENANCE_CHANNEL_ID": "maintenance",
}
ID = re.compile(r"[0-9]{16,20}")
MAX_RESPONSE = 4 * 1024 * 1024
MAX_FEED = 256 * 1024
MAX_IMAGE = 3 * 1024 * 1024
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
ROOT = Path(__file__).resolve().parents[2]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def messages(channel, token):
    request = urllib.request.Request(
        f"{API}/channels/{channel}/messages?limit=50",
        headers={"Authorization": f"Bot {token}", "User-Agent": "TrueMeowLauncherNews/1"},
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=12) as response:
            body = response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Discord HTTP {error.code} for channel {channel}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError(f"Unable to fetch channel {channel}") from None
    if len(body) > MAX_RESPONSE:
        raise RuntimeError(f"Response too large for channel {channel}")
    try:
        result = json.loads(body)
    except (ValueError, UnicodeError):
        raise RuntimeError(f"Invalid Discord response for channel {channel}") from None
    if not isinstance(result, list) or any(not isinstance(msg, dict) for msg in result):
        raise RuntimeError(f"Unexpected message list for channel {channel}")
    if result and all(not msg.get("content") for msg in result):
        raise RuntimeError(f"No readable message content in channel {channel}; check Message Content Intent")
    return result


def article(message, category):
    if message.get("type") not in (0, 19) or message.get("webhook_id") or message.get("author", {}).get("bot"):
        return None
    content = message.get("content")
    if not isinstance(content, str):
        return None
    first, _, remaining = content.replace("\r\n", "\n").strip().partition("\n")
    if first.strip() != "!launcher":
        return None

    title, _, body = remaining.partition("\n")
    title = " ".join(title.split())
    body = "".join(c if c.isprintable() or c == "\n" else " " for c in body).strip()
    summary = " ".join(body.split())
    message_id = str(message.get("id", ""))
    if not title or len(title) > 100 or not title.isprintable() or not body or len(body) > 2000 or not ID.fullmatch(message_id):
        raise RuntimeError("A marked post is invalid; use a title of 1–100 characters and a body of 1–2000 characters")
    try:
        stamp = dt.datetime.fromisoformat(message["timestamp"])
        if stamp.tzinfo is None:
            raise ValueError()
        published_at = stamp.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("A marked post has an invalid timestamp") from None

    return {
        "id": message_id,
        "category": category,
        "title": title,
        "summary": summary if len(summary) <= 220 else summary[:219] + "…",
        "body": body,
        "published_at": published_at,
    }


def attachment_image(message):
    for attachment in message.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        content_type = attachment.get("content_type")
        extension = IMAGE_TYPES.get(content_type)
        key = str(attachment.get("id", ""))
        size = attachment.get("size")
        dimensions = (attachment.get("width"), attachment.get("height"))
        if (not extension or not ID.fullmatch(key) or type(size) is not int
                or not 0 < size <= MAX_IMAGE
                or not all(type(d) is int and 0 < d <= 4096 for d in dimensions)):
            continue
        urls = []
        for url in (attachment.get("url"), attachment.get("proxy_url")):
            if not isinstance(url, str):
                continue
            try:
                parts = urlsplit(url)
            except ValueError:
                continue
            if parts.scheme != "https" or parts.netloc not in {"cdn.discordapp.com", "media.discordapp.net"}:
                continue
            if re.fullmatch(rf"/attachments/[0-9]{{16,20}}/{key}/[^/]+", parts.path) and url not in urls:
                urls.append(url)
        if urls:
            return urls, extension, key
    return None


def image_matches(data, extension):
    return {
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    }.get(extension, False)


def fetch_image(url, extension):
    # Signed attachment URLs stay inside this worker. Do not log or publish them.
    request = urllib.request.Request(url, headers={"User-Agent": "TrueMeowLauncherNews/1", "Accept": "image/png,image/jpeg,image/webp"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=12) as response:
            data = response.read(MAX_IMAGE + 1)
    except urllib.error.HTTPError as error:
        print(f"Discord image HTTP {error.code}", file=sys.stderr)
        return None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException):
        print("Unable to download Discord image", file=sys.stderr)
        return None
    if len(data) > MAX_IMAGE or not image_matches(data, extension):
        print(f"Unexpected Discord image format or size for {extension} ({len(data)} bytes)", file=sys.stderr)
        return None
    return data


def publish_image(path, image, download=fetch_image):
    urls, extension, _ = image
    if path.is_file() and 0 < path.stat().st_size <= MAX_IMAGE:
        with path.open("rb") as file:
            if image_matches(file.read(12), extension):
                return True
    data = next((data for url in urls if (data := download(url, extension)) is not None), None)
    if data is None:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)
    return True


def collect(channels, fetch, image_dir=None, download=fetch_image, image_post_id="", existing_images=None):
    articles = {}
    for channel, category in channels.items():
        for message in fetch(channel):
            item = article(message, category)
            if item:
                articles[item["id"]] = (item, attachment_image(message))
    newest = sorted(articles.values(), key=lambda row: (row[0]["published_at"], row[0]["id"]), reverse=True)[:32]
    existing_images = existing_images or {}
    result = []
    for item, image in newest:
        if image is not None and image_dir is not None:
            _, extension, key = image
            filename = f"{item['id']}-{key}.{extension}"
            image_path = f"news-images/{filename}"
            if item["id"] == image_post_id or existing_images.get(item["id"]) == image_path:
                if publish_image(image_dir / filename, image, download):
                    item["image"] = image_path
                else:
                    print(f"Image unavailable for post {item['id']}; keeping text only", file=sys.stderr)
        result.append(item)
    if image_post_id and not any(item["id"] == image_post_id and item.get("image") for item in result):
        raise RuntimeError(f"No supported attachment was published for post {image_post_id}")
    return {"schema": 1, "articles": result}


def main():
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Set the DISCORD_BOT_TOKEN repository secret")
    channels = {}
    for key, category in CHANNELS.items():
        channel = os.environ.get(key, "").strip()
        if not channel:
            continue
        if not ID.fullmatch(channel) or channel in channels:
            raise RuntimeError(f"Invalid or duplicate channel ID for {key}")
        channels[channel] = category
    if not channels:
        raise RuntimeError("Configure at least one channel ID")
    path = ROOT / "launcher-data" / "news.json"
    image_post_id = os.environ.get("NEWS_IMAGE_POST_ID", "").strip()
    if image_post_id and not ID.fullmatch(image_post_id):
        raise RuntimeError("Invalid Discord message ID for image publication")
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"articles": []}
    existing_images = {item["id"]: item["image"] for item in previous["articles"] if "image" in item}
    feed = collect(channels, lambda channel: messages(channel, token), path.parent / "news-images",
                   image_post_id=image_post_id, existing_images=existing_images)
    path.parent.mkdir(parents=True, exist_ok=True)
    output = json.dumps(feed, ensure_ascii=False, indent=2) + "\n"
    if len(output.encode("utf-8")) > MAX_FEED:
        raise RuntimeError("Public feed exceeds the launcher size limit")
    temp = path.with_suffix(".json.tmp")
    temp.write_text(output, encoding="utf-8")
    temp.replace(path)
    print(f"Prepared {len(feed['articles'])} public articles")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
