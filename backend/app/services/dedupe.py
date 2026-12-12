"""Merge the same song found on different platforms into one UnifiedTrack with several badges."""
import re
import unicodedata
from collections import defaultdict

from ..models import Source, SourceRef, UnifiedTrack

PLAY_PRIORITY: tuple[Source, ...] = ("youtube", "soundcloud", "spotify", "apple")   # who becomes `source`
META_PRIORITY: tuple[Source, ...] = ("spotify", "apple", "youtube", "soundcloud")   # cleanest title/artist/album
COVER_PRIORITY: tuple[Source, ...] = ("apple", "spotify", "youtube", "soundcloud")  # best artwork
DURATION_TOLERANCE = 15  # seconds: longer gaps usually mean live / remix / extended version

_NOISE = re.compile(r"\s*[\(\[][^\)\]]*\b(?:official|video|audio|lyrics?|visuali[sz]er|remaster(?:ed)?|explicit|hd|hq|clip|mv)\b[^\)\]]*[\)\]]", re.I)
_REMASTER_TAIL = re.compile(r"\s-\s.*\bremaster(?:ed)?\b.*$", re.I)
_FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:feat|ft|featuring)\b\.?\s+[^\)\]]*[\)\]]?", re.I)
_ARTIST_SPLIT = re.compile(r",|&|;|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bx\b|\band\b| и ", re.I)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str) -> str:
    s = _strip_accents(s).lower()
    s = _NOISE.sub(" ", s)
    s = _REMASTER_TAIL.sub("", s)
    s = _FEAT.sub(" ", s)
    s = re.sub(r"[^\w\s]|_", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def primary_artist(artist: str) -> str:
    a = re.sub(r"\s*-\s*topic$", "", artist.strip(), flags=re.I)
    return norm(_ARTIST_SPLIT.split(a)[0])


def _first(variants: list[UnifiedTrack], order, attr: str):
    for src in order:
        for v in variants:
            if v.source == src and getattr(v, attr):
                return getattr(v, attr)
    return None


def _build(variants: list[UnifiedTrack]) -> UnifiedTrack:
    variants = sorted(variants, key=lambda v: PLAY_PRIORITY.index(v.source))
    primary = variants[0]
    refs: list[SourceRef] = [r for v in variants for r in v.available_on]
    return UnifiedTrack(
        id=primary.id, source=primary.source, stream_url=primary.stream_url,
        title=_first(variants, META_PRIORITY, "title") or primary.title,
        artist=_first(variants, META_PRIORITY, "artist") or primary.artist,
        album=_first(variants, META_PRIORITY, "album"),
        cover_url=_first(variants, COVER_PRIORITY, "cover_url"),
        duration=primary.duration or _first(variants, META_PRIORITY, "duration"),
        available_on=refs,
    )


def merge(per_source: dict[str, list[UnifiedTrack]]) -> list[UnifiedTrack]:
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    groups: list[dict] = []
    for _, tracks in per_source.items():
        for rank, t in enumerate(tracks):
            key = (norm(t.title), primary_artist(t.artist))
            target = None
            for g in buckets[key]:
                d = g["dur"]
                same_len = d is None or t.duration is None or abs(d - t.duration) <= DURATION_TOLERANCE
                if same_len and t.source not in g["sources"]:   # never fold two hits of one platform together
                    target = g
                    break
            if target is None:
                target = {"variants": [], "sources": set(), "score": 0.0, "dur": t.duration}
                buckets[key].append(target)
                groups.append(target)
            target["variants"].append(t)
            target["sources"].add(t.source)
            target["score"] += 1.0 / (rank + 1)
            target["dur"] = target["dur"] or t.duration
    groups.sort(key=lambda g: g["score"] + 0.15 * (len(g["sources"]) - 1), reverse=True)
    return [_build(g["variants"]) for g in groups]
