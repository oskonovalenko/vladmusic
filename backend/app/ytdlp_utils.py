"""Thin synchronous wrappers over yt-dlp. Call them through asyncio.to_thread()."""
import time
from urllib.parse import parse_qs, urlparse

from yt_dlp import YoutubeDL

from .config import Settings


def base_opts(s: Settings) -> dict:
    o: dict = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 10}
    if s.ytdlp_proxy:
        o["proxy"] = s.ytdlp_proxy
    if s.ytdlp_cookies_file:
        o["cookiefile"] = s.ytdlp_cookies_file
    return o


def page_url(track_id: str) -> str | None:
    """Page that yt-dlp can extract audio from, or None for sources we cannot stream directly."""
    source, _, native = track_id.partition(":")
    if source == "youtube":
        return f"https://www.youtube.com/watch?v={native}"
    if source == "soundcloud":
        return native
    return None


def extract_audio(url: str, s: Settings) -> dict:
    """Return {url, headers, ext, expires, duration} for the best audio-only format."""
    opts = {**base_opts(s), "format": "bestaudio[ext=m4a]/bestaudio/best", "skip_download": True}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info and info.get("entries"):
        info = info["entries"][0]
    if not info or not info.get("url"):
        raise RuntimeError("yt-dlp returned no playable URL")
    exp = parse_qs(urlparse(info["url"]).query).get("expire")
    return {
        "url": info["url"],
        "headers": info.get("http_headers") or {},
        "ext": info.get("ext"),
        "expires": float(exp[0]) if exp and exp[0].isdigit() else time.time() + s.stream_cache_ttl,
        "duration": info.get("duration"),
    }
