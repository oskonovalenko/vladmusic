from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    spotify_market: str = "US"
    itunes_country: str = "US"

    db_path: str = "data/library.db"
    cors_origins: list[str] = ["http://localhost:5173"]
    # the Claude artifact runs on a *.claudeusercontent.com / claude.ai origin; localhost for local dev
    cors_origin_regex: str = r"https://([\w-]+\.)*(claude\.ai|claudeusercontent\.com)|http://(localhost|127\.0\.0\.1)(:\d+)?"
    static_dir: str = "static"         # if it contains index.html it is served at "/" (same-origin player)

    provider_timeout: float = 8.0      # seconds, per provider
    search_cache_ttl: int = 60         # seconds
    stream_cache_ttl: int = 1800       # direct audio URLs expire; keep them short
    prewarm_matches: bool = True       # match Spotify/Apple hits to YouTube in background

    ytdlp_proxy: str = ""
    ytdlp_cookies_file: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
