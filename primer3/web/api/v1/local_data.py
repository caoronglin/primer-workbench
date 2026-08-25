"""Local-first directory data catalog endpoints."""
from fastapi import APIRouter

from ...schemas.local_data import LocalDataCatalogRequest, LocalDataCatalogResponse
from ...services.local_data_service import catalog_local_data

router = APIRouter(tags=["local-data"])


@router.post("/local-data/catalog", response_model=LocalDataCatalogResponse)
def scan_local_data(body: LocalDataCatalogRequest | None = None):
    """List supported reference/template files under the configured local root."""
    return catalog_local_data(body.directory if body else None)
