from typing import Protocol

from ..models import Source, SourceRef, UnifiedTrack


class ProviderError(Exception):
    pass


class ProviderDisabled(ProviderError):
    """Provider is not configured (e.g. no Spotify credentials)."""


class Provider(Protocol):
    name: Source

    async def search(self, q: str, limit: int) -> list[UnifiedTrack]: ...


def make_track(*, source: Source, native_id: str, title: str, artist: str, album: str | None = None,
               duration: int | None = None, cover_url: str | None = None, url: str | None = None) -> UnifiedTrack:
    tid = f"{source}:{native_id}"
    return UnifiedTrack(
        id=tid, title=title.strip(), artist=artist.strip() or "Unknown", album=album or None,
        duration=int(duration) if duration else None, cover_url=cover_url, source=source,
        available_on=[SourceRef(source=source, id=tid, url=url)],
    )
