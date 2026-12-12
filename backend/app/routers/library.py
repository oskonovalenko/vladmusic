from fastapi import APIRouter, HTTPException, Query, Request

from ..models import PlaylistDetail, PlaylistIn, PlaylistOut, UnifiedTrack

router = APIRouter(prefix="/api", tags=["library"])


def _db(request: Request):
    return request.app.state.db


# ---- likes -------------------------------------------------------------
@router.get("/library/likes", response_model=list[UnifiedTrack])
async def likes(request: Request):
    return await _db(request).likes()


@router.post("/library/likes", status_code=201)
async def like(request: Request, track: UnifiedTrack):
    await _db(request).like(track)
    return {"ok": True}


@router.delete("/library/likes")
async def unlike(request: Request, id: str = Query(...)):
    if not await _db(request).unlike(id):
        raise HTTPException(404, "not in likes")
    return {"ok": True}


# ---- playlists (tracks from any platform can be mixed) ------------------
@router.get("/playlists", response_model=list[PlaylistOut])
async def playlists(request: Request):
    return await _db(request).playlists()


@router.post("/playlists", response_model=PlaylistOut, status_code=201)
async def create_playlist(request: Request, body: PlaylistIn):
    return await _db(request).create_playlist(body.name, body.description)


@router.get("/playlists/{pid}", response_model=PlaylistDetail)
async def playlist(request: Request, pid: int):
    p = await _db(request).playlist(pid)
    if not p:
        raise HTTPException(404, "playlist not found")
    return p


@router.put("/playlists/{pid}", response_model=PlaylistDetail)
async def update_playlist(request: Request, pid: int, body: PlaylistIn):
    if not await _db(request).rename_playlist(pid, body.name, body.description):
        raise HTTPException(404, "playlist not found")
    return await _db(request).playlist(pid)


@router.delete("/playlists/{pid}")
async def delete_playlist(request: Request, pid: int):
    if not await _db(request).delete_playlist(pid):
        raise HTTPException(404, "playlist not found")
    return {"ok": True}


@router.post("/playlists/{pid}/tracks", status_code=201)
async def add_track(request: Request, pid: int, track: UnifiedTrack):
    if not await _db(request).add_to_playlist(pid, track):
        raise HTTPException(404, "playlist not found")
    return {"ok": True}


@router.delete("/playlists/{pid}/tracks")
async def remove_track(request: Request, pid: int, id: str = Query(...)):
    if not await _db(request).remove_from_playlist(pid, id):
        raise HTTPException(404, "track not in playlist")
    return {"ok": True}


@router.put("/playlists/{pid}/order")
async def reorder(request: Request, pid: int, ids: list[str]):
    await _db(request).reorder_playlist(pid, ids)
    return {"ok": True}
