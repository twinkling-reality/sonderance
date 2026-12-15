"""Domain APIRouter modules for the Sonderance FastAPI v1 API."""

from __future__ import annotations

from sonderance.api.routers.community import router as community_router
from sonderance.api.routers.dynamics import router as dynamics_router
from sonderance.api.routers.health_auth import router as health_auth_router
from sonderance.api.routers.knowledge_graph import router as knowledge_graph_router
from sonderance.api.routers.sources_ingestion import router as sources_ingestion_router
from sonderance.api.routers.understanding import router as understanding_router

ALL_ROUTERS = (
    health_auth_router,
    sources_ingestion_router,
    knowledge_graph_router,
    dynamics_router,
    community_router,
    understanding_router,
)

__all__ = [
    "ALL_ROUTERS",
    "community_router",
    "dynamics_router",
    "health_auth_router",
    "knowledge_graph_router",
    "sources_ingestion_router",
    "understanding_router",
]
