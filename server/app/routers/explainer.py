"""Placeholder router for the Explainer variant (future).

The Explainer variant will be built later and will consume the shared
primitives established in Phase 0. This file reserves the route namespace.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["explainer"])

# POST /api/page will be added by the Explainer implementation plan.
