from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
async def health_endpoint(request: Request) -> dict:
    return {
        "status": "ok",
        "service": "lucrum-api",
        "started_at": getattr(request.app.state, "started_at", None),
    }


@router.get("/test")
async def test_endpoint(request: Request) -> dict:
    return {
        "status": "ok",
        "message": "Lucrum backend is reachable",
        "started_at": getattr(request.app.state, "started_at", None),
    }
