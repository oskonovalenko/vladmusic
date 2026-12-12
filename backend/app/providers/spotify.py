import asyncio
import base64
import time

import httpx

from ..config import Settings
from ..models import UnifiedTrack
from .base import ProviderDisabled, ProviderError, make_track


class SpotifyProvider:
    """Spotify Web API, client-credentials flow (catalogue search only; Spotify gives no audio)."""
    name = "spotify"

    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self.client, self.s = client, settings
        self._token: str | None = None
        self._exp = 0.0
        self._lock = asyncio.Lock()

    async def _get_token(self) -> str:
        if not (self.s.spotify_client_id and self.s.spotify_client_secret):
            raise ProviderDisabled("SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET not set")
        async with self._lock:
            if self._token and time.time() < self._exp - 30:
                return self._token
            basic = base64.b64encode(f"{self.s.spotify_client_id}:{self.s.spotify_client_secret}".encode()).decode()
            r = await self.client.post("https://accounts.spotify.com/api/token",
                                       data={"grant_type": "client_credentials"},
                                       headers={"Authorization": f"Basic {basic}"})
            if r.status_code != 200:
                raise ProviderError(f"token request failed: HTTP {r.status_code}")
            j = r.json()
            self._token, self._exp = j["access_token"], time.time() + int(j.get("expires_in", 3600))
            return self._token

    async def search(self, q: str, limit: int) -> list[UnifiedTrack]:
        token = await self._get_token()
        r = await self.client.get("https://api.spotify.com/v1/search",
                                  params={"q": q, "type": "track", "limit": min(limit, 50), "market": self.s.spotify_market},
                                  headers={"Authorization": f"Bearer {token}"})
        if r.status_code == 401:
            self._token = None
        if r.status_code != 200:
            raise ProviderError(f"HTTP {r.status_code}")
        out = []
        for it in r.json().get("tracks", {}).get("items", []):
            imgs = it.get("album", {}).get("images") or []
            out.append(make_track(
                source="spotify", native_id=it["id"], title=it["name"],
                artist=", ".join(a["name"] for a in it.get("artists", [])),
                album=it.get("album", {}).get("name"), duration=round(it.get("duration_ms", 0) / 1000),
                cover_url=imgs[0]["url"] if imgs else None,
                url=(it.get("external_urls") or {}).get("spotify"),
            ))
        return out
