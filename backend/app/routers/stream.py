from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..models import ResolveResponse, UnifiedTrack
from ..services.resolver import NotResolvable

router = APIRouter(prefix="/api", tags=["stream"])
_FORWARD = {"user-agent", "referer", "origin", "accept", "accept-language"}


@router.post("/resolve", response_model=ResolveResponse)
async def resolve(request: Request, track: UnifiedTrack, direct: bool = False):
    """Prepare playback in the background-friendly way: returns a same-origin URL for <audio>.
    For Spotify/Apple tracks this transparently finds the YouTube Music equivalent."""
    try:
        r = await request.app.state.resolver.resolve(track.id, track)
    except NotResolvable as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        raise HTTPException(502, f"could not extract audio: {e}")
    return ResolveResponse(id=track.id, stream_url=f"/api/audio?id={quote(track.id, safe='')}", via=r.via,
                           matched=r.matched, expires_at=r.expires, direct_url=r.url if direct else None)


@router.get("/audio")
async def audio(request: Request, id: str = Query(...)):
    """Range-aware audio proxy: no CORS problems, no IP-locked googlevideo URLs leaking to the browser."""
    resolver, client = request.app.state.resolver, request.app.state.client
    for attempt in (0, 1):
        try:
            r = await resolver.resolve(id)
        except NotResolvable as e:
            raise HTTPException(404, str(e))
        except Exception as e:
            raise HTTPException(502, str(e))
        headers = {k: v for k, v in r.headers.items() if k.lower() in _FORWARD}
        if rng := request.headers.get("range"):
            headers["Range"] = rng
        up = await client.send(client.build_request("GET", r.url, headers=headers), stream=True)
        if up.status_code in (403, 404, 410) and attempt == 0:   # signed URL expired -> re-resolve once
            await up.aclose()
            resolver.invalidate(id)
            continue
        if up.status_code >= 400:
            await up.aclose()
            raise HTTPException(502, f"upstream HTTP {up.status_code}")
        out = {k: up.headers[k] for k in ("content-type", "content-length", "content-range") if k in up.headers}
        out["accept-ranges"] = "bytes"

        async def body(up=up):
            try:
                async for chunk in up.aiter_raw():
                    yield chunk
            finally:
                await up.aclose()

        return StreamingResponse(body(), status_code=up.status_code, headers=out)
    raise HTTPException(502, "stream unavailable")
