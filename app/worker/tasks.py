import asyncio
import uuid

from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.logging import configure_logging
from app.services.ingestion import process_document


def ingest_document(document_id: str) -> None:
    """RQ entrypoint (sync). Each job gets a fresh event loop and engine."""
    configure_logging(get_settings().log_level)

    async def run() -> None:
        try:
            await process_document(uuid.UUID(document_id))
        finally:
            await dispose_engine()

    asyncio.run(run())
