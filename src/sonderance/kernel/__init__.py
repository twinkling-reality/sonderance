"""Ring 0 Immutable Epistemic Kernel.

Architectural Invariant:
`sonderance.kernel` MUST NOT import from `ingestion`, `discovery`, `dynamics`,
`community`, `understanding`, `worker`, or `api`. All outer rings depend unidirectionally on `kernel`.
"""

from sonderance.kernel.db import (
    Base,
    PortableJSON,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
    session_scope,
)
from sonderance.kernel.jobs import (
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    renew_job_lease,
    request_job_cancellation,
    update_job_progress,
)

__all__ = [
    "Base",
    "PortableJSON",
    "build_engine",
    "build_session_factory",
    "claim_next_job",
    "complete_job",
    "enqueue_job",
    "fail_job",
    "init_fts5_if_sqlite",
    "init_postgres_search_if_postgresql",
    "renew_job_lease",
    "request_job_cancellation",
    "session_scope",
    "update_job_progress",
]
