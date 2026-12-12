"""Unified data model shared by every provider, the library and the API.

Python side uses snake_case, JSON uses camelCase, so the TypeScript interface is:

    interface UnifiedTrack {
      id: string;                 // "<source>:<native id>"
      title: string;
      artist: string;
      album: string | null;
      duration: number | null;    // seconds
      coverUrl: string | null;
      source: 'youtube' | 'soundcloud' | 'spotify' | 'apple';  // primary / best playable
      streamUrl: string | null;
      availableOn: { source: Source; id: string; url: string | null }[];  // platform badges
    }
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Source = Literal["youtube", "soundcloud", "spotify", "apple"]
PLAYABLE: tuple[Source, ...] = ("youtube", "soundcloud")  # sources we can stream directly


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SourceRef(CamelModel):
    source: Source
    id: str                      # full id "<source>:<native>"
    url: str | None = None       # page on the platform


class UnifiedTrack(CamelModel):
    id: str
    title: str
    artist: str
    album: str | None = None
    duration: int | None = None
    cover_url: str | None = None
    source: Source
    stream_url: str | None = None
    available_on: list[SourceRef] = Field(default_factory=list)


class SearchResponse(CamelModel):
    query: str
    results: list[UnifiedTrack]
    errors: dict[str, str] = Field(default_factory=dict)   # provider -> reason (partial results are fine)
    took_ms: int


class ResolveResponse(CamelModel):
    id: str
    stream_url: str              # same-origin proxy URL, safe for <audio src>
    via: str                     # id that is actually streamed (e.g. matched YouTube video)
    matched: bool                # True when a Spotify/Apple track was mapped to YouTube
    expires_at: float
    direct_url: str | None = None


class PlaylistIn(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""


class PlaylistOut(CamelModel):
    id: int
    name: str
    description: str = ""
    created_at: float
    track_count: int = 0


class PlaylistDetail(PlaylistOut):
    tracks: list[UnifiedTrack] = Field(default_factory=list)
