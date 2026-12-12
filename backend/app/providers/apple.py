import httpx

from ..config import Settings
from ..models import UnifiedTrack
from .base import ProviderError, make_track


class AppleMusicProvider:
    """Apple Music catalogue via the public iTunes Search API (no key). Only 30 s previews exist, so no streaming."""
    name = "apple"

    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self.client, self.s = client, settings

    async def search(self, q: str, limit: int) -> list[UnifiedTrack]:
        r = await self.client.get("https://itunes.apple.com/search",
                                  params={"term": q, "media": "music", "entity": "song", "limit": min(limit, 50),
                                          "country": self.s.itunes_country})
        if r.status_code != 200:
            raise ProviderError(f"HTTP {r.status_code}")
        out = []
        for it in r.json().get("results", []):
            if not it.get("trackId"):
                continue
            art = it.get("artworkUrl100")
            out.append(make_track(
                source="apple", native_id=str(it["trackId"]), title=it.get("trackName", ""),
                artist=it.get("artistName", ""), album=it.get("collectionName"),
                duration=round(it.get("trackTimeMillis", 0) / 1000),
                cover_url=art.replace("100x100", "600x600") if art else None, url=it.get("trackViewUrl"),
            ))
        return out
