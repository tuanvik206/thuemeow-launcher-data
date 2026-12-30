"""Publish only explicitly marked announcements from configured Discord channels."""

import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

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


def collect(channels, fetch):
    articles = {}
    for channel, category in channels.items():
        for message in fetch(channel):
            item = article(message, category)
            if item:
                articles[item["id"]] = item
    return {"schema": 1, "articles": sorted(
        articles.values(), key=lambda item: (item["published_at"], item["id"]), reverse=True
    )[:32]}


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
    feed = collect(channels, lambda channel: messages(channel, token))
    path = ROOT / "launcher-data" / "news.json"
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
