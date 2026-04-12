from fastapi import APIRouter

from app.api.routes.auth import router as auth_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.optimizer import router as optimizer_router
from app.api.routes.proxy import router as proxy_router
from app.api.routes.system import router as system_router

router = APIRouter()
router.include_router(system_router)
router.include_router(auth_router)
router.include_router(inventory_router)
router.include_router(optimizer_router)
router.include_router(proxy_router)

__all__ = ["router"]
