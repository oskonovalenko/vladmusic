import asyncio
import time

from ..config import Settings
from ..models import PLAYABLE, SearchResponse, UnifiedTrack
from ..providers.base import Provider, ProviderDisabled
from .cache import TTLCache
from .dedupe import merge
from .resolver import Resolver


class SearchService:
    def __init__(self, settings: Settings, providers: dict[str, Provider], resolver: Resolver) -> None:
        self.s, self.providers, self.resolver = settings, providers, resolver
        self.cache = TTLCache(256)
        self._bg: set[asyncio.Task] = set()
        self._sem = asyncio.Semaphore(2)

    async def _one(self, p: Provider, q: str, limit: int):
        try:
            return p.name, await asyncio.wait_for(p.search(q, limit), self.s.provider_timeout), None
        except ProviderDisabled as e:
            return p.name, [], f"disabled: {e}"
        except asyncio.TimeoutError:
            return p.name, [], "timeout"
        except Exception as e:  # one broken platform must never break the whole search
            return p.name, [], f"{type(e).__name__}: {e}"

    async def search(self, q: str, limit: int = 10, sources: list[str] | None = None) -> SearchResponse:
        t0 = time.perf_counter()
        chosen = [p for n, p in self.providers.items() if not sources or n in sources]
        key = (q.strip().lower(), limit, tuple(sorted(p.name for p in chosen)))
        cached = self.cache.get(key)
        if cached:
            return cached.model_copy(update={"took_ms": 0})
        outcomes = await asyncio.gather(*(self._one(p, q, limit) for p in chosen))   # parallel
        per_source = {name: tracks for name, tracks, _ in outcomes}
        errors = {name: err for name, _, err in outcomes if err}
        results = merge(per_source)[: limit * 3]
        resp = SearchResponse(query=q, results=results, errors=errors, took_ms=round((time.perf_counter() - t0) * 1000))
        if not errors:
            self.cache.set(key, resp, self.s.search_cache_ttl)
        if self.s.prewarm_matches:
            self._prewarm(results)
        return resp

    def _prewarm(self, results: list[UnifiedTrack]) -> None:
        for t in results[:5]:
            if t.source in PLAYABLE:
                continue                       # already streamable, nothing to match
            task = asyncio.create_task(self._warm(t))
            self._bg.add(task)
            task.add_done_callback(self._bg.discard)

    async def _warm(self, t: UnifiedTrack) -> None:
        async with self._sem:
            await self.resolver.warm(t)
