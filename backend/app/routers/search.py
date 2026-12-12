from fastapi import APIRouter, Query, Request

from ..models import SearchResponse

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search", response_model=SearchResponse)
async def search(request: Request,
                 q: str = Query(..., min_length=1, max_length=200),
                 limit: int = Query(10, ge=1, le=30, description="max hits requested from each platform"),
                 sources: str | None = Query(None, description="comma list: youtube,soundcloud,spotify,apple")):
    wanted = [s.strip() for s in sources.split(",") if s.strip()] if sources else None
    return await request.app.state.search.search(q, limit, wanted)
