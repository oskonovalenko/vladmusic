import asyncio

from yt_dlp import YoutubeDL

from ..config import Settings
from ..models import UnifiedTrack
from ..ytdlp_utils import base_opts
from .base import make_track


class SoundCloudProvider:
    """SoundCloud search through yt-dlp's `scsearchN:` pseudo-URL (no API key needed)."""
    name = "soundcloud"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _search_sync(self, q: str, limit: int) -> list[dict]:
        opts = {**base_opts(self.settings), "extract_flat": True, "skip_download": True}
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"scsearch{limit}:{q}", download=False)
        return (info or {}).get("entries") or []

    async def search(self, q: str, limit: int) -> list[UnifiedTrack]:
        entries = await asyncio.to_thread(self._search_sync, q, limit)
        out = []
        for e in entries:
            url = e.get("webpage_url") or e.get("url")
            if not url or not e.get("title"):
                continue
            thumbs = e.get("thumbnails") or []
            cover = e.get("thumbnail") or (thumbs[-1].get("url") if thumbs else None)
            if cover:
                cover = cover.replace("-large.", "-t500x500.")
            out.append(make_track(
                source="soundcloud", native_id=url, title=e["title"],
                artist=e.get("uploader") or e.get("channel") or "", duration=e.get("duration"),
                cover_url=cover, url=url,
            ))
        return out
