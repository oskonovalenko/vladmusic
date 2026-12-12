from contextlib import asynccontextmanager

import os

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import Settings, get_settings
from .db import Database
from .providers.apple import AppleMusicProvider
from .providers.soundcloud import SoundCloudProvider
from .providers.spotify import SpotifyProvider
from .providers.youtube_music import YouTubeMusicProvider
from .routers import library, search, stream
from .services.resolver import Resolver
from .services.search import SearchService

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def default_providers(client: httpx.AsyncClient, s: Settings) -> dict:
    return {
        "youtube": YouTubeMusicProvider(),
        "soundcloud": SoundCloudProvider(s),
        "spotify": SpotifyProvider(client, s),
        "apple": AppleMusicProvider(client, s),
    }


def create_app(settings: Settings | None = None, provider_factory=default_providers) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=60.0), follow_redirects=True, headers={"User-Agent": UA})
        db = Database(settings.db_path)
        await db.connect()
        providers = provider_factory(client, settings)
        resolver = Resolver(settings, providers["youtube"], db)
        app.state.client, app.state.db, app.state.resolver = client, db, resolver
        app.state.search = SearchService(settings, providers, resolver)
        yield
        await db.close()
        await client.aclose()

    app = FastAPI(title="Music Aggregator", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_origin_regex=settings.cors_origin_regex,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Range", "Accept-Ranges"])

    @app.middleware("http")
    async def private_network(request, call_next):
        # Chrome Private Network Access: an https page may call http://localhost only if the preflight allows it
        resp = await call_next(request)
        if request.method == "OPTIONS" and request.headers.get("access-control-request-private-network"):
            resp.headers["Access-Control-Allow-Private-Network"] = "true"
        return resp
    for r in (search.router, stream.router, library.router):
        app.include_router(r)

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    if os.path.isfile(os.path.join(settings.static_dir, "index.html")):   # same-origin player: no CORS at all
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="player")
    return app


app = create_app()
