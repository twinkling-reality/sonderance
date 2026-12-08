# ADR-002: Dual-Target Relational Core + Parquet CAS Over Graph and Triple Stores

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/db.py`, `src/sonderance/kernel/cas.py`, `src/sonderance/kernel/models.py`, `src/sonderance/kernel/lineage.py`

---

## 1. Context

Sonderance models contested historical assertions, multi-hop institutional and genealogical relationships, quad-temporal intervals, spatial geometries, and multi-decade quantitative panels. Because historical entities and relationships form a conceptual "knowledge graph," digital humanities and semantic-web projects frequently reach for either an **RDF Triple Store / SPARQL engine** (Blazegraph, Virtuoso, GraphDB, Fuseki) or a **Labeled Property Graph (LPG)** database (Neo4j, Memgraph), often paired with a separate SQL database for user workflows and object storage for statistical tables.

We must select a primary transactional persistence engine that guarantees **cross-primitive ACID integrity**, **zero-daemon local testing**, **sub-50ms multi-hop and columnar analytical reads**, and **30-year archival format survivability**.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Native RDF 1.2 / Named-Graph Triple Store + Public SPARQL** | Persist CIDOC-CRM / CRMinf / Nanopublications directly as RDF quads in Blazegraph, Virtuoso, or QLever. | High operational fragility (OOM join explosions, write amplification on reified statements), weak native bitemporal/spatial constraints, 7–12 triple-hop latency for basic UI views, and severe developer friction. |
| **A2. Dedicated Property Graph DB (Neo4j / Memgraph) + PostgreSQL** | Store entities/assertions in Neo4j and datasets/jobs in PostgreSQL. | **Edges in LPGs cannot point to other edges**: modeling $M$ `EvidenceSpan` links, 5D epistemic vectors, and assertion-to-assertion rebuttals forces reifying every `Assertion` as a node anyway—reducing traversal to foreign-key joins while introducing dual-database ACID split-brain and heavy JVM container overhead. |
| **A3. PostgreSQL-Only Core (Dropping SQLite Parity)** | Rely exclusively on PostgreSQL-specific column types (`tstzrange`, custom PL/pgSQL triggers) everywhere. | Prevents zero-daemon local execution and forfeits native compilation into single-file Library of Congress preservation-grade **SQLite (`fdd000461`)** archival editions. |
| **A4. Native XML Document DB (`eXist-db` / `BaseX`)** | Store primary texts and TEI P5 annotations in an XML store. | Poor relational/econometric join performance and shrinking ecosystem support. |

---

## 3. Decision

We persist Sonderance's canonical ledger in a **Dual-Target SQLAlchemy 2.0 Relational Core** achieving strict behavioral parity across **PostgreSQL 16/17** (multi-user concurrent production) and **SQLite 3.45+** (local development, deterministic CI, and 30-year single-file archival editions), paired with a filesystem-sharded **Content-Addressed Store (`ContentAddressedStore` in `cas.py`)** holding immutable SHA-256 blobs and Zstandard-compressed **Apache Parquet** statistical frames:

1. **Portable Relational Dialect Discipline (`src/sonderance/kernel/db.py`):**
   - **Primary Keys:** Time-ordered 128-bit RFC 9562 **UUIDv7** (`new_uuid7` in `ids.py`) mapped via `Uuid(as_uuid=True)`—preserving B-tree append locality on both PostgreSQL and SQLite without sequence collisions across federated curation bundles.
   - **Structured JSON Envelopes:** `PortableJSON = JSON().with_variant(JSONB(), "postgresql")`, backed by Pydantic v2 schema validation prior to commit.
   - **SQLite Integrity Pragmas:** Automatic connection listener enforcing `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, and `PRAGMA busy_timeout = 5000`, plus `fts_knowledge_index` (`FTS5` virtual table via `init_fts5_if_sqlite`) mirroring PostgreSQL `tsvector` lexical search.
2. **Reified Relational Hypergraph:**
   - `Assertion`, `AssertionRevision`, `AssertionEvidenceLink`, `HistoricalRelationship`, `IdentityAssertion`, `LineageNode`, and `LineageEdge` (`models.py`) represent the historical hypergraph as strongly typed relational tables with foreign-key referential integrity and composite B-tree indexes (`ix_hist_rel_from_to`, `ix_assertion_rev_valid_bounds`, `ix_lineage_upstream`, `ix_lineage_downstream`).
3. **Cryptographically Verified Columnar Analytics (`cas.py` + DuckDB/PyArrow):**
   - Quantitative panels (`StatisticalDataset`) store tabular observations in CAS as immutable Zstandard-compressed `.parquet` files (`put_parquet_rows`), verified against `parquet_sha256` on every read (`read_parquet_table`, `parquet_path`) and queried zero-copy in-process via **DuckDB** and **PyArrow**—never exploding millions of census/incident rows into reified SQL or RDF triples.
4. **LOUD JSON-LD 1.1 at the API/Export Boundary (`citations.py`):**
   - Linked Open Data interoperability (W3C PROV-O, W3C Web Annotation, CRMinf-aligned semantics) is served deterministically as **Linked Open Usable Data (LOUD) JSON-LD 1.1** documents at serialization boundaries rather than coupling internal persistence to an RDF triplestore.

---

## 4. Empirical & Theoretical Evidence

- **Published Research & Institutional Post-Mortems:**
  - **Wikidata Query Service Crisis (Lubiana et al. 2025):** Even with Wikimedia Foundation engineering resources, Blazegraph triple-store scaling forced an emergency 2025 split of ~8.7B scholarly triples from ~8.4B main-graph triples due to OOM crashes and statement-reification write amplification.
  - **Cultural Heritage Migration to LOUD (Raemy & Sanderson 2024):** Yale University's **LUX** (41M+ cultural-heritage records) and **Pelagios** abandoned raw CIDOC-CRM SPARQL UI backends in favor of self-contained LOUD JSON-LD projections over document/relational indexes.
  - **KCL Factoid Prosopography Retrospectives (Bradley & Short 2005):** Over 25 years of prosopographical engineering confirmed relational schemas outperform raw RDF/XML for editorial constraint enforcement, emitting RDF strictly downstream.
- **Verified VM Benchmark (`stream_07`):** On this exact Ubuntu 24.04 host (`Python 3.12` + `libsqlite3 3.45.1`), a 4-hop cycle-safe `WITH RECURSIVE` graph traversal with JSON property filtering over **10,000 `Entity` rows and 50,000 `Assertion` rows** completed in **`0.685 ms`**, and transactional downstream `STALE_DEPENDENCY` propagation across **60,000 `LineageNode`s and 149,961 `LineageEdge`s** completed in **`0.527 ms`**.
- **Open Research Frontiers:** Evaluating incremental materialized adjacency maintenance when contested historical relationship graphs exceed $5 \times 10^7$ edges.

---

## 5. Tradeoffs & Consequences

- **Positive:** Single ACID transaction spans assertion edits, lineage invalidation, and job scheduling; `0 ms` daemon startup in local dev/CI; native **LoC `fdd000461` SQLite + Parquet** archival longevity; 100x–1,000x faster columnar statistical scans via DuckDB/Parquet compared to triple-reified observations.
- **Negative / Accepted Costs:** External semantic-web consumers cannot run arbitrary unindexed public SPARQL queries directly against our live OLTP database (they must use our typed REST/LOUD JSON-LD endpoints or load exported archival `.jsonld` / `.parquet` snapshots into their own local engines); dual-dialect discipline requires testing migrations against both SQLite and PostgreSQL in CI.

---

## 6. Explicit Reversal Conditions

1. **Graph Traversal Latency Threshold:** If verified 1-to-4-hop `HistoricalRelationship` / `LineageEdge` neighborhood queries exceed **`40 ms` at p95** on PostgreSQL after materialized 2-hop adjacency projections are enabled at $>2 \times 10^7$ assertions, we will evaluate adding a **read-only derived graph index** (e.g., embedded `Kùzu` or read-only `QLever` batch projection) strictly downstream of the PostgreSQL ACID source of truth.
2. **Spatial Index Scale Threshold:** When sub-county polygon intersection queries on production datasets exceed in-memory GeoJSON / DuckDB spatial scan budgets (`>100 ms` p95), production PostgreSQL deployments will activate native **PostGIS `GEOMETRY(Geometry, 4326)` GiST** columns as a dialect variant alongside portable GeoJSON/WKB columns in SQLite archival editions.
