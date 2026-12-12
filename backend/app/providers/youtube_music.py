import asyncio
import re
import threading

from ytmusicapi import YTMusic

from ..models import UnifiedTrack
from .base import make_track


def _hires(url: str | None) -> str | None:
    # lh3.googleusercontent.com/...=w120-h120-l90-rj  ->  =w600-h600
    return re.sub(r"=w\d+-h\d+", "=w600-h600", url) if url else url


class YouTubeMusicProvider:
    name = "youtube"

    def __init__(self) -> None:
        self._yt: YTMusic | None = None
        self._lock = threading.Lock()   # ytmusicapi wraps a shared requests.Session

    def _search_sync(self, q: str, limit: int, kind: str) -> list[dict]:
        with self._lock:
            if self._yt is None:
                self._yt = YTMusic()
            return self._yt.search(q, filter=kind, limit=limit)

    async def search(self, q: str, limit: int, kind: str = "songs") -> list[UnifiedTrack]:
        raw = await asyncio.to_thread(self._search_sync, q, limit, kind)
        out = []
        for r in raw:
            t = self._map(r)
            if t:
                out.append(t)
        return out

    @staticmethod
    def _map(r: dict) -> UnifiedTrack | None:
        vid = r.get("videoId")
        if not vid or not r.get("title"):
            return None
        artists = ", ".join(a["name"] for a in (r.get("artists") or []) if a.get("name"))
        thumbs = r.get("thumbnails") or []
        return make_track(
            source="youtube", native_id=vid, title=r["title"], artist=artists or r.get("author", ""),
            album=(r.get("album") or {}).get("name"), duration=r.get("duration_seconds"),
            cover_url=_hires(thumbs[-1]["url"]) if thumbs else None,
            url=f"https://music.youtube.com/watch?v={vid}",
        )
