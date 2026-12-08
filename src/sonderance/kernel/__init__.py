"""Ring 0 Immutable Epistemic Kernel.

Architectural Invariant:
`sonderance.kernel` MUST NOT import from `ingestion`, `discovery`, `dynamics`,
`community`, `understanding`, or `api`. All outer rings depend unidirectionally on `kernel`.
"""
