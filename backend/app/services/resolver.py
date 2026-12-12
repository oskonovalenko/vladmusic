"""Turn any UnifiedTrack into a playable audio URL.

* YouTube / SoundCloud  -> yt-dlp direct audio URL.
* Spotify / Apple       -> find the same recording on YouTube Music (scored match, cached in SQLite),
                           then stream that.
"""
import asyncio
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

from .. import ytdlp_utils
from ..config import Settings
from ..db import Database
from ..models import PLAYABLE, UnifiedTrack
from ..providers.youtube_music import YouTubeMusicProvider
from .cache import TTLCache
from .dedupe import norm, primary_artist

MIN_MATCH_SCORE = 0.62
_BAD_WORDS = ("live", "cover", "remix", "karaoke", "sped up", "slowed", "instrumental", "reverb", "8d", "nightcore")


class NotResolvable(Exception):
    pass


@dataclass
class Resolved:
    url: str
    headers: dict
    expires: float
    via: str          # id actually streamed
    matched: bool


def match_score(meta: UnifiedTrack, cand: UnifiedTrack) -> float:
    t = SequenceMatcher(None, norm(meta.title), norm(cand.title)).ratio()
    ma, ca = primary_artist(meta.artist), norm(cand.artist)
    a = 1.0 if ma and ma in ca else SequenceMatcher(None, ma, primary_artist(cand.artist)).ratio()
    score = 0.5 * t + 0.3 * a
    if meta.duration and cand.duration:
        d = abs(meta.duration - cand.duration)
        score += 0.2 if d <= 3 else 0.1 if d <= 8 else -0.2 if d > 20 else 0.0
    else:
        score += 0.05
    mt, ct = meta.title.lower(), cand.title.lower()
    if any(w in ct and w not in mt for w in _BAD_WORDS):
        score -= 0.25
    return score


class Resolver:
    def __init__(self, settings: Settings, yt: YouTubeMusicProvider, db: Database) -> None:
        self.s, self.yt, self.db = settings, yt, db
        self.cache = TTLCache()
        self._inflight: dict[str, asyncio.Task] = {}

    def invalidate(self, track_id: str) -> None:
        self.cache.pop(track_id)

    # ---- matching Spotify/Apple -> YouTube -------------------------------
    async def match_youtube(self, meta: UnifiedTrack) -> tuple[str, float]:
        hit = await self.db.get_match(meta.id)
        if hit:
            return hit
        query = f"{meta.artist.split(',')[0]} {meta.title}"
        best: tuple[float, UnifiedTrack] | None = None
        for kind in ("songs", "videos"):
            cands = await self.yt.search(query, 6, kind)
            for c in cands:
                sc = match_score(meta, c)
                if not best or sc > best[0]:
                    best = (sc, c)
            if best and best[0] >= MIN_MATCH_SCORE:
                break
        if not best or best[0] < MIN_MATCH_SCORE:
            raise NotResolvable(f"no confident YouTube match for '{meta.artist} - {meta.title}'")
        yt_id = best[1].id
        await self.db.put_match(meta.id, yt_id, best[0])
        return yt_id, best[0]

    async def warm(self, meta: UnifiedTrack) -> None:
        """Background pre-match so pressing play only needs the yt-dlp step."""
        try:
            await self.match_youtube(meta)
        except Exception:
            pass

    # ---- resolving -------------------------------------------------------
    async def resolve(self, track_id: str, hint: UnifiedTrack | None = None) -> Resolved:
        cached = self.cache.get(track_id)
        if cached:
            return cached
        task = self._inflight.get(track_id)
        if task is None:   # coalesce parallel requests (player + prefetch) into one yt-dlp run
            task = asyncio.create_task(self._do(track_id, hint))
            self._inflight[track_id] = task
            task.add_done_callback(lambda _t: self._inflight.pop(track_id, None))
        return await asyncio.shield(task)

    async def _extract(self, via: str, matched: bool) -> Resolved:
        page = ytdlp_utils.page_url(via)
        if not page:
            raise NotResolvable(f"{via} is not directly streamable")
        info = await asyncio.to_thread(ytdlp_utils.extract_audio, page, self.s)
        return Resolved(info["url"], info["headers"], min(info["expires"] - 60, time.time() + self.s.stream_cache_ttl), via, matched)

    async def _do(self, track_id: str, hint: UnifiedTrack | None) -> Resolved:
        meta = hint or await self.db.get_track(track_id)
        errors: list[str] = []
        # 1) native variants we can stream (youtube first, then soundcloud)
        direct = [track_id] if track_id.split(":")[0] in PLAYABLE else []
        if meta:
            direct += [r.id for r in meta.available_on if r.source in PLAYABLE and r.id not in direct]
        direct.sort(key=lambda i: PLAYABLE.index(i.split(":")[0]))
        res = None
        for via in direct:
            try:
                res = await self._extract(via, matched=False)
                break
            except Exception as e:                 # try the next platform
                errors.append(f"{via}: {e}")
        # 2) Spotify / Apple only -> find the equivalent on YouTube Music
        if res is None:
            if meta is None:
                hit = await self.db.get_match(track_id)
                if not hit:
                    raise NotResolvable("unknown track: send full track metadata to /api/resolve first")
                yt_id = hit[0]
            else:
                yt_id, _ = await self.match_youtube(meta)
            res = await self._extract(yt_id, matched=True)
        self.cache.set(track_id, res, max(30, res.expires - time.time()))
        return res
