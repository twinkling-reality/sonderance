"""Verified Wikidata CC0 1.0 Adapter with `P248` ("stated in") provenance enforcement."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    index_fts_document_if_available,
    persist_source_artifact,
)
from sonderance.ingestion.security import assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import (
    ComprehensionMode,
    CorroborationProfile,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    Polarity,
    PublicationState,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_json_bytes,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EntityAlias,
    EvidenceSpan,
    SourceArtifact,
)

_QID_RE = re.compile(r"^Q[1-9]\d*$")

_PROPERTY_LABELS: dict[str, str] = {
    "P31": "instance_of",
    "P17": "country",
    "P131": "located_in_administrative_entity",
    "P244": "loc_authority_id",
    "P276": "location",
    "P569": "date_of_birth",
    "P570": "date_of_death",
    "P580": "start_time",
    "P582": "end_time",
    "P585": "point_in_time",
    "P625": "coordinate_location",
    "P710": "participant",
    "P1120": "number_of_deaths",
    "P1225": "nara_id",
    "P1339": "number_of_injured",
}


@dataclass(frozen=True, slots=True)
class ParsedWikidataClaim:
    """Structured Wikidata statement audited for `P248` ('stated in') archival provenance."""

    qid: str
    property_id: str
    property_label: str
    value: Any
    rank: str
    stated_in_qids: tuple[str, ...]
    reference_urls: tuple[str, ...]
    authority_ids: tuple[str, ...]
    has_verified_reference: bool
    evidentiary_status: EvidentiaryStatus


@dataclass(frozen=True, slots=True)
class ParsedWikidataEntity:
    """CC0 structured Wikidata entity record (strictly excluding CC BY-SA Wikipedia sitelinks)."""

    qid: str
    concept_uri: str
    label_en: str
    description_en: str | None
    aliases_by_lang: dict[str, tuple[str, ...]]
    claims: tuple[ParsedWikidataClaim, ...]
    raw_entity_dict: dict[str, Any]


@dataclass(frozen=True, slots=True)
class WikidataIngestionResult:
    """Persisted Kernel objects produced from ingesting a Wikidata QID."""

    source_artifact: SourceArtifact
    entity: Entity
    assertions: tuple[Assertion, ...]
    parsed_entity: ParsedWikidataEntity


def _parse_wikibase_datavalue(datavalue: dict[str, Any]) -> Any:
    dv_type = datavalue.get("type")
    val = datavalue.get("value")
    if dv_type == "wikibase-entityid" and isinstance(val, dict):
        return str(val.get("id") or "")
    if dv_type == "time" and isinstance(val, dict):
        raw_time = str(val.get("time") or "").lstrip("+")
        precision = int(val.get("precision", 11))
        date_part = raw_time.split("T", 1)[0]
        parts = date_part.split("-")
        if len(parts) >= 3 and not date_part.startswith("-"):
            year_s, month_s, day_s = parts[0], parts[1], parts[2]
            if precision >= 11 and month_s != "00" and day_s != "00":
                return f"{int(year_s):04d}-{int(month_s):02d}-{int(day_s):02d}"
            if precision == 10 and month_s != "00":
                return f"{int(year_s):04d}-{int(month_s):02d}"
            if precision == 9:
                return f"{int(year_s):04d}"
            if precision == 8:
                return f"{str(int(year_s)).zfill(4)[:3]}X"
        return raw_time
    if dv_type == "quantity" and isinstance(val, dict):
        amt_str = str(val.get("amount") or "0").lstrip("+")
        try:
            as_float = float(amt_str)
            return int(as_float) if as_float.is_integer() else as_float
        except ValueError:
            return amt_str
    if dv_type == "globecoordinate" and isinstance(val, dict):
        return {
            "latitude": val.get("latitude"),
            "longitude": val.get("longitude"),
            "precision": val.get("precision"),
        }
    if dv_type == "monolingualtext" and isinstance(val, dict):
        return str(val.get("text") or "")
    return val


def _extract_statement_references(
    references: list[dict[str, Any]],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    stated_in: list[str] = []
    ref_urls: list[str] = []
    auth_ids: list[str] = []

    for ref in references:
        snaks = ref.get("snaks")
        if not isinstance(snaks, dict):
            continue
        for p248_snak in snaks.get("P248", []):
            if isinstance(p248_snak, dict) and isinstance(p248_snak.get("datavalue"), dict):
                target_qid = _parse_wikibase_datavalue(p248_snak["datavalue"])
                if isinstance(target_qid, str) and target_qid and target_qid not in stated_in:
                    stated_in.append(target_qid)
        for p854_snak in snaks.get("P854", []):
            if isinstance(p854_snak, dict) and isinstance(p854_snak.get("datavalue"), dict):
                url_val = _parse_wikibase_datavalue(p854_snak["datavalue"])
                if isinstance(url_val, str) and url_val and url_val not in ref_urls:
                    ref_urls.append(url_val)
        for auth_prop in ("P244", "P1225", "P214"):
            for auth_snak in snaks.get(auth_prop, []):
                if isinstance(auth_snak, dict) and isinstance(auth_snak.get("datavalue"), dict):
                    aid = _parse_wikibase_datavalue(auth_snak["datavalue"])
                    tag = f"{auth_prop}:{aid}"
                    if aid and tag not in auth_ids:
                        auth_ids.append(tag)

    return tuple(stated_in), tuple(ref_urls), tuple(auth_ids)


class WikidataEntityAdapter:
    """Verified Tier-1 CC0 adapter for Wikidata MediaWiki (`wbgetentities`) and SPARQL JSON."""

    adapter_name: str = "wikidata_cc0"
    MEDIAWIKI_API_URL: str = "https://www.wikidata.org/w/api.php"
    SPARQL_URL: str = "https://query.wikidata.org/sparql"
    CC0_URI: str = "https://creativecommons.org/publicdomain/zero/1.0/"

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self._owns_client = client is None
        self._user_agent = user_agent or settings.user_agent
        self._timeout = (
            settings.http_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={"User-Agent": self._user_agent},
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=settings.wikidata_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get_json(
        self,
        url: str,
        *,
        params: dict[str, str],
        accept: str = "application/json",
    ) -> dict[str, Any]:
        assert_domain_permitted(url)
        self.rate_limiter.acquire()
        response = self._client.get(
            url,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": accept,
            },
        )
        if response.status_code in {403, 429}:
            raise ArchivalUpstreamError(
                f"Wikidata returned HTTP {response.status_code}; verify rate limit and User-Agent."
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ArchivalUpstreamError("Expected JSON object from Wikidata endpoint.")
        return payload

    def parse_entity_payload(self, qid: str, entity_dict: dict[str, Any]) -> ParsedWikidataEntity:
        """Parse a `wbgetentities` entity dictionary and audit `P248` ('stated in') references."""
        clean_entity = {k: v for k, v in entity_dict.items() if k != "sitelinks"}

        labels = clean_entity.get("labels", {})
        label_en = qid
        if isinstance(labels, dict):
            if isinstance(labels.get("en"), dict) and labels["en"].get("value"):
                label_en = str(labels["en"]["value"])
            else:
                for entry in labels.values():
                    if isinstance(entry, dict) and entry.get("value"):
                        label_en = str(entry["value"])
                        break

        descriptions = clean_entity.get("descriptions", {})
        desc_en: str | None = None
        if isinstance(descriptions, dict) and isinstance(descriptions.get("en"), dict):
            raw_desc = descriptions["en"].get("value")
            if raw_desc:
                desc_en = str(raw_desc)

        aliases_by_lang: dict[str, tuple[str, ...]] = {}
        raw_aliases = clean_entity.get("aliases", {})
        if isinstance(raw_aliases, dict):
            for lang, items in raw_aliases.items():
                if isinstance(items, list):
                    vals = tuple(
                        str(it["value"])
                        for it in items
                        if isinstance(it, dict) and it.get("value")
                    )
                    if vals:
                        aliases_by_lang[str(lang)] = vals

        parsed_claims: list[ParsedWikidataClaim] = []
        raw_claims = clean_entity.get("claims", {})
        if isinstance(raw_claims, dict):
            for prop_id, statements in raw_claims.items():
                if not isinstance(statements, list):
                    continue
                prop_id_str = str(prop_id)
                prop_label = _PROPERTY_LABELS.get(prop_id_str, prop_id_str)
                for stmt in statements:
                    if not isinstance(stmt, dict):
                        continue
                    mainsnak = stmt.get("mainsnak")
                    if not isinstance(mainsnak, dict) or mainsnak.get("snaktype") != "value":
                        continue
                    datavalue = mainsnak.get("datavalue")
                    if not isinstance(datavalue, dict):
                        continue
                    value = _parse_wikibase_datavalue(datavalue)
                    rank = str(stmt.get("rank") or "normal")
                    refs_raw = stmt.get("references")
                    refs_list = refs_raw if isinstance(refs_raw, list) else []
                    stated_in, ref_urls, auth_ids = _extract_statement_references(refs_list)
                    has_p248 = len(stated_in) > 0

                    if rank == "deprecated":
                        ev_status = EvidentiaryStatus.REFUTED_BY_EVIDENCE
                    elif not has_p248:
                        # Mandatory epistemic downgrade when `P248` ("stated in") is absent
                        ev_status = EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED
                    elif len(stated_in) >= 2:
                        ev_status = EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
                    else:
                        ev_status = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS

                    parsed_claims.append(
                        ParsedWikidataClaim(
                            qid=qid,
                            property_id=str(prop_id),
                            property_label=prop_label,
                            value=value,
                            rank=rank,
                            stated_in_qids=stated_in,
                            reference_urls=ref_urls,
                            authority_ids=auth_ids,
                            has_verified_reference=has_p248,
                            evidentiary_status=ev_status,
                        )
                    )

        return ParsedWikidataEntity(
            qid=qid,
            concept_uri=f"http://www.wikidata.org/entity/{qid}",
            label_en=label_en,
            description_en=desc_en,
            aliases_by_lang=aliases_by_lang,
            claims=tuple(parsed_claims),
            raw_entity_dict=clean_entity,
        )

    def fetch_entity(self, qid: str) -> ParsedWikidataEntity:
        """Fetch a single Wikidata QID via MediaWiki `wbgetentities` and audit `P248` references."""
        normalized_qid = qid.strip().upper()
        if not _QID_RE.match(normalized_qid):
            raise ValueError(f"Invalid Wikidata QID: {qid!r}")

        payload = self._get_json(
            self.MEDIAWIKI_API_URL,
            params={
                "action": "wbgetentities",
                "ids": normalized_qid,
                "props": "labels|descriptions|aliases|claims",
                "format": "json",
            },
        )
        entities = payload.get("entities")
        if not isinstance(entities, dict) or normalized_qid not in entities:
            raise ArchivalUpstreamError(f"Wikidata entity {normalized_qid} not found in response.")
        entity_dict = entities[normalized_qid]
        if not isinstance(entity_dict, dict) or "missing" in entity_dict:
            raise ArchivalUpstreamError(f"Wikidata entity {normalized_qid} is missing.")
        return self.parse_entity_payload(normalized_qid, entity_dict)

    def search_entities(self, query: str, *, limit: int = 5, language: str = "en") -> list[str]:
        """Search Wikidata entity QIDs via `wbsearchentities`."""
        cleaned = query.strip()
        if _QID_RE.match(cleaned.upper()):
            return [cleaned.upper()]
        payload = self._get_json(
            self.MEDIAWIKI_API_URL,
            params={
                "action": "wbsearchentities",
                "search": cleaned,
                "language": language,
                "format": "json",
                "limit": str(max(1, min(limit, 50))),
            },
        )
        hits = payload.get("search", [])
        if not isinstance(hits, list):
            return []
        return [
            str(h["id"])
            for h in hits
            if isinstance(h, dict) and isinstance(h.get("id"), str) and _QID_RE.match(h["id"])
        ]

    def query_sparql(self, sparql: str) -> list[dict[str, Any]]:
        """Execute a read-only SPARQL query against WDQS and audit optional `?statedIn` bindings."""
        payload = self._get_json(
            self.SPARQL_URL,
            params={"query": sparql, "format": "json"},
            accept="application/sparql-results+json",
        )
        results_obj = payload.get("results", {})
        bindings = results_obj.get("bindings", []) if isinstance(results_obj, dict) else []
        if not isinstance(bindings, list):
            return []

        rows: list[dict[str, Any]] = []
        for binding in bindings:
            if not isinstance(binding, dict):
                continue
            flat: dict[str, Any] = {
                k: v.get("value") for k, v in binding.items() if isinstance(v, dict)
            }
            stated_in_val = flat.get("statedIn") or flat.get("p248")
            flat["evidentiary_status"] = (
                EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS.value
                if stated_in_val
                else EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED.value
            )
            rows.append(flat)
        return rows

    def entity_to_bundle(self, parsed: ParsedWikidataEntity) -> IngestedSourceBundle:
        """Serialize a parsed Wikidata entity into a CC0 `IngestedSourceBundle`."""
        date_edtf: str | None = None
        for claim in parsed.claims:
            if claim.property_id in {"P585", "P580", "P569"} and isinstance(claim.value, str):
                try:
                    parse_edtf(claim.value)
                    date_edtf = claim.value
                    break
                except EDTFParseError:
                    continue

        summary_lines = [
            f"Wikidata {parsed.qid}: {parsed.label_en}",
            parsed.description_en or "",
        ]
        for claim in parsed.claims:
            refs = ", ".join(claim.stated_in_qids) if claim.stated_in_qids else "UNREFERENCED"
            summary_lines.append(
                f"{claim.property_id} ({claim.property_label}) = {claim.value} "
                f"[P248={refs}; status={claim.evidentiary_status.value}]"
            )

        return IngestedSourceBundle(
            uri=f"https://www.wikidata.org/entity/{parsed.qid}",
            title=f"Wikidata CC0 Entity {parsed.qid}: {parsed.label_en}",
            source_type="KNOWLEDGE_GRAPH_ENTITY",
            raw_bytes=canonical_json_bytes(parsed.raw_entity_dict),
            raw_text="\n".join(line for line in summary_lines if line),
            holding_institution="Wikidata (Wikimedia Foundation)",
            reported_edtf=date_edtf,
            copyright_status_uri=self.CC0_URI,
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            metadata={
                "adapter": self.adapter_name,
                "qid": parsed.qid,
                "referenced_claim_count": sum(1 for c in parsed.claims if c.has_verified_reference),
                "unreferenced_claim_count": sum(
                    1 for c in parsed.claims if not c.has_verified_reference
                ),
            },
        )

    def fetch_bundles(self, query: str, *, limit: int = 10) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        qids = self.search_entities(query, limit=limit)
        return [self.entity_to_bundle(self.fetch_entity(qid)) for qid in qids]

    def ingest_entity(
        self,
        session: Session,
        cas: ContentAddressedStore,
        qid: str,
        *,
        entity_type: str = "HISTORICAL_ENTITY",
    ) -> WikidataIngestionResult:
        """Fetch a Wikidata QID, persist CC0 SourceArtifact + Entity + P248-audited Assertions."""
        settings = get_settings()
        parsed = self.fetch_entity(qid)
        bundle = self.entity_to_bundle(parsed)
        wd_source = persist_source_artifact(session, cas, bundle)
        wd_source_lnode = register_lineage_node(
            session,
            node_kind="SOURCE",
            object_id=wd_source.id,
            ark_id=wd_source.ark_id,
            content_sha256=wd_source.content_sha256,
        )

        entity = session.scalar(select(Entity).where(Entity.wikidata_qid == parsed.qid))
        if entity is None:
            ent_id = new_uuid7()
            entity = Entity(
                id=ent_id,
                ark_id=mint_ark(
                    ArkObjectKind.ENTITY,
                    ent_id,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                entity_type=entity_type,
                canonical_label=parsed.label_en,
                description=parsed.description_en,
                wikidata_qid=parsed.qid,
            )
            session.add(entity)
            session.flush()

            existing_aliases: set[tuple[str, str]] = set()
            for lang_code, variants in parsed.aliases_by_lang.items():
                for variant in variants:
                    key = (lang_code, variant)
                    if key not in existing_aliases:
                        existing_aliases.add(key)
                        session.add(
                            EntityAlias(
                                entity_id=entity.id,
                                name_variant=variant,
                                language_code=lang_code,
                                alias_kind="WIKIDATA_ALIAS",
                            )
                        )
            session.flush()

        default_valid_edtf = wd_source.reported_edtf or "1900/2026"
        created_assertions: list[Assertion] = []

        for claim in parsed.claims:
            quote = (
                f"{claim.property_id} ({claim.property_label}) = {claim.value} "
                f"[P248={', '.join(claim.stated_in_qids) if claim.stated_in_qids else 'UNREFERENCED'}"
            )
            full_text = wd_source.raw_text or quote
            idx = full_text.find(quote)
            char_start = idx if idx >= 0 else 0
            char_end = char_start + len(quote) if idx >= 0 else len(full_text)
            exact_quote = full_text[char_start:char_end]

            supporting_spans: list[EvidenceSpan] = []

            if not claim.has_verified_reference:
                span_id = new_uuid7()
                wd_span = EvidenceSpan(
                    id=span_id,
                    ark_id=mint_ark(
                        ArkObjectKind.SPAN,
                        span_id,
                        naan=settings.ark_naan,
                        shoulder=settings.ark_shoulder,
                    ),
                    source_id=wd_source.id,
                    exact_quote=exact_quote,
                    char_start=char_start,
                    char_end=char_end,
                    span_sha256=canonical_sha256(
                        {"source_id": wd_source.id, "quote": exact_quote, "prop": claim.property_id}
                    ),
                )
                session.add(wd_span)
                session.flush()
                supporting_spans.append(wd_span)
            else:
                # Materialize each distinct `P248` ("stated in") cited source so independent
                # provenance chains reflect true source genealogy rather than crowdsourced echo.
                for p248_qid in claim.stated_in_qids:
                    ref_uri = f"https://www.wikidata.org/entity/{p248_qid}#stated-in-reference"
                    ref_payload = {
                        "stated_in_qid": p248_qid,
                        "cited_by_qid": parsed.qid,
                        "property_id": claim.property_id,
                        "reference_urls": list(claim.reference_urls),
                        "authority_ids": list(claim.authority_ids),
                    }
                    ref_source = persist_source_artifact(
                        session,
                        cas,
                        uri=ref_uri,
                        title=f"Wikidata P248 Cited Authority {p248_qid}",
                        source_type="BIBLIOGRAPHIC_AUTHORITY_REFERENCE",
                        raw_bytes=canonical_json_bytes(ref_payload),
                        raw_text=f"Stated in {p248_qid}: {parsed.label_en} {claim.property_label} = {claim.value}",
                        holding_institution="Wikidata P248 Reference Graph",
                        copyright_status_uri=self.CC0_URI,
                        metadata=ref_payload,
                    )
                    rspan_id = new_uuid7()
                    rspan_quote = ref_source.raw_text or p248_qid
                    rspan = EvidenceSpan(
                        id=rspan_id,
                        ark_id=mint_ark(
                            ArkObjectKind.SPAN,
                            rspan_id,
                            naan=settings.ark_naan,
                            shoulder=settings.ark_shoulder,
                        ),
                        source_id=ref_source.id,
                        exact_quote=rspan_quote,
                        char_start=0,
                        char_end=len(rspan_quote),
                        span_sha256=canonical_sha256(
                            {"source_id": ref_source.id, "quote": rspan_quote}
                        ),
                    )
                    session.add(rspan)
                    session.flush()
                    supporting_spans.append(rspan)

            indep_chains = count_independent_provenance_chains(
                session, [sp.id for sp in supporting_spans]
            )

            valid_edtf = default_valid_edtf
            if claim.property_id in {"P585", "P580", "P582", "P569", "P570"} and isinstance(
                claim.value, str
            ):
                try:
                    parse_edtf(claim.value)
                    valid_edtf = claim.value
                except EDTFParseError:
                    valid_edtf = default_valid_edtf
            bounds = parse_edtf(valid_edtf)

            vec = EpistemicStateVector(
                comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING,
                polarity=(
                    Polarity.EXPLICITLY_NEGATED
                    if claim.rank == "deprecated"
                    else Polarity.AFFIRMED
                ),
                evidentiary_status=claim.evidentiary_status,
                corroboration_profile=CorroborationProfile(
                    supporting_evidence_span_count=len(supporting_spans),
                    independent_provenance_chain_count=indep_chains,
                ),
                extraction_calibration=ExtractionCalibration(
                    origin_mode=ExtractionOriginMode.DETERMINISTIC_RULE,
                    extractor_id=self.adapter_name,
                    span_entailment_prob=1.0,
                    human_review_status=HumanReviewStatus.PENDING_EXPERT_REVIEW,
                ),
            )

            asrt_id = new_uuid7()
            salt = generate_record_salt()
            obj_payload: dict[str, Any] = {
                "wikidata_property": claim.property_id,
                "property_label": claim.property_label,
                "value": claim.value,
                "rank": claim.rank,
                "p248_stated_in": list(claim.stated_in_qids),
                "reference_urls": list(claim.reference_urls),
                "authority_ids": list(claim.authority_ids),
            }
            summary = (
                f"Wikidata {parsed.qid} ({parsed.label_en}) asserts "
                f"{claim.property_label} ({claim.property_id}) = {claim.value}"
            )
            canonical_payload = {
                "assertion_id": asrt_id,
                "subject_qid": parsed.qid,
                "predicate": f"wikidata:{claim.property_id}",
                "object_value": obj_payload,
                "valid_edtf": valid_edtf,
                "epistemic_status": claim.evidentiary_status.value,
            }

            asrt = Assertion(
                id=asrt_id,
                ark_id=mint_ark(
                    ArkObjectKind.ASSERTION,
                    asrt_id,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                subject_entity_id=entity.id,
                predicate=f"wikidata:{claim.property_id}",
                object_value_json=obj_payload,
                publication_state=PublicationState.DRAFT_QUARANTINE.value,
                record_salt_hex=salt,
            )
            session.add(asrt)
            session.flush()

            rev = AssertionRevision(
                ark_id=mint_ark(
                    ArkObjectKind.ASSERTION,
                    asrt_id,
                    version=1,
                    naan=settings.ark_naan,
                    shoulder=settings.ark_shoulder,
                ),
                assertion_id=asrt.id,
                version_number=1,
                summary_statement=summary,
                valid_edtf=valid_edtf,
                valid_min_start=bounds.min_start,
                valid_max_start=bounds.max_start,
                valid_min_end=bounds.min_end,
                valid_max_end=bounds.max_end,
                valid_precision=bounds.precision.value,
                valid_set_semantics=bounds.set_semantics.value,
                comprehension_mode=vec.comprehension_mode.value,
                polarity=vec.polarity.value,
                evidentiary_status=vec.evidentiary_status.value,
                epistemic_vector_json=vec.model_dump(mode="json"),
                created_by=self.adapter_name,
                change_rationale=(
                    f"Ingested CC0 Wikidata claim {claim.property_id} "
                    f"(P248 references: {list(claim.stated_in_qids) or 'none -> downgraded'})."
                ),
                canonical_sha256=canonical_sha256(canonical_payload),
                salted_commitment_hex=salted_envelope_commitment(salt, canonical_payload),
            )
            session.add(rev)
            session.flush()
            asrt.current_revision_id = rev.id

            for sp in supporting_spans:
                session.add(
                    AssertionEvidenceLink(
                        assertion_revision_id=rev.id,
                        evidence_span_id=sp.id,
                        stance=EvidenceStance.SUPPORTS.value,
                        note="Wikidata P248 reference check",
                    )
                )

            asrt_lnode = register_lineage_node(
                session,
                node_kind="ASSERTION",
                object_id=asrt.id,
                ark_id=asrt.ark_id,
                content_sha256=rev.canonical_sha256,
            )
            add_lineage_dependency(
                session,
                upstream_node_id=wd_source_lnode.id,
                downstream_node_id=asrt_lnode.id,
                derivation_role="EXTRACTED_CLAIM",
            )
            index_fts_document_if_available(
                session,
                doc_kind="ASSERTION_REVISION",
                object_id=rev.id,
                ark_id=rev.ark_id,
                title_or_predicate=asrt.predicate,
                body_text=rev.summary_statement,
            )
            created_assertions.append(asrt)

        session.flush()
        return WikidataIngestionResult(
            source_artifact=wd_source,
            entity=entity,
            assertions=tuple(created_assertions),
            parsed_entity=parsed,
        )
