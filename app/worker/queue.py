"""RQ queue wiring. The API enqueues; `rq worker ingestion` (see docker-compose) runs jobs."""

import uuid

from app.core.config import get_settings

QUEUE_NAME = "ingestion"


def enqueue_document(document_id: uuid.UUID) -> str:
    from redis import Redis
    from rq import Queue, Retry

    conn = Redis.from_url(get_settings().redis_url)
    q = Queue(QUEUE_NAME, connection=conn)
    job = q.enqueue(
        "app.worker.tasks.ingest_document",
        str(document_id),
        job_timeout=600,
        retry=Retry(max=2, interval=[10, 30]),
    )
    return job.id
