"""Historical Entity Resolution: Exclusion-era multilingual normalizer, Fellegi-Sunter linkage, and signed correlation clustering."""

from __future__ import annotations

import contextlib
import hashlib
import math
import re
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.edtf import (
    EDTFParseError,
    FuzzyTemporalBounds,
    definitely_before,
    definitely_cooccurs,
    parse_edtf,
    possibly_overlaps_or_cooccurs,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionRevision,
    Entity,
    EntityAlias,
    IdentityAssertion,
)

# Hard negative constraint link statuses preventing transitive cluster collapse
CANNOT_LINK_DISTINCT_HOMONYM = "CANNOT_LINK_DISTINCT_HOMONYM"
CANNOT_LINK_IMPOSSIBLE = "CANNOT_LINK_IMPOSSIBLE"
STRICT_COREFERENCE = "STRICT_COREFERENCE"
PROBABLE_COREFERENCE = "PROBABLE_COREFERENCE"
AMBIGUOUS_CANDIDATE = "AMBIGUOUS_CANDIDATE"
UNLINKED_NON_MATCH = "UNLINKED_NON_MATCH"

_HARD_CANNOT_LINK_STATUSES = frozenset(
    {
        CANNOT_LINK_DISTINCT_HOMONYM,
        CANNOT_LINK_IMPOSSIBLE,
        "CANNOT_LINK",
    }
)

_GENERATIONAL_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_TITLES_TO_STRIP = frozenset({"mr", "mrs", "ms", "miss", "dr", "rev", "prof", "hon", "capt", "col"})

# Culturally specific Chinese (Cantonese / Taishanese / Wade-Giles / Postal / Pinyin) cognates.
# Strictly avoids Anglo Soundex collapse (e.g., Wong != Wing != Wang; Lee != Lowe != Lui).
_CJK_ROMANIZATION_EQUIVALENCES: dict[str, str] = {
    # Li / Lee (李)
    "lee": "cjk_li",
    "li": "cjk_li",
    # Chen / Chan / Chun / Chin (陳)
    "chun": "cjk_chen",
    "chan": "cjk_chen",
    "chen": "cjk_chen",
    "chin": "cjk_chen",
    # Huang / Wong / Hwang (黃)
    "wong": "cjk_huang",
    "huang": "cjk_huang",
    "hwang": "cjk_huang",
    # Zhang / Chang / Cheung (張)
    "cheung": "cjk_zhang",
    "chang": "cjk_zhang",
    "zhang": "cjk_zhang",
    # Liu / Lau / Lew (劉)
    "lau": "cjk_liu",
    "liu": "cjk_liu",
    "lew": "cjk_liu",
    # Ng / Eng / Ung (伍 / 吳)
    "ng": "cjk_ng",
    "eng": "cjk_ng",
    "ung": "cjk_ng",
    # Zhao / Chao / Chew / Chiu (趙)
    "chew": "cjk_zhao",
    "chiu": "cjk_zhao",
    "chao": "cjk_zhao",
    "zhao": "cjk_zhao",
    # Lin / Lum / Lam (林)
    "lum": "cjk_lin",
    "lam": "cjk_lin",
    "lin": "cjk_lin",
    # Yang / Yeung (楊)
    "yeung": "cjk_yang",
    "yang": "cjk_yang",
    # Zeng / Tsang / Tseng (曾)
    "tsang": "cjk_zeng",
    "tseng": "cjk_zeng",
    "zeng": "cjk_zeng",
    # Kuang / Kwong (鄺)
    "kwong": "cjk_kuang",
    "kuang": "cjk_kuang",
    # Fang / Fong (方)
    "fong": "cjk_fang",
    "fang": "cjk_fang",
    # Cai / Tsai (蔡)
    "tsai": "cjk_cai",
    "cai": "cjk_cai",
    # Xu / Hsu (許 / 徐)
    "hsu": "cjk_xu",
    "xu": "cjk_xu",
    # Zhou / Chou / Chow (周)
    "chow": "cjk_zhou",
    "chou": "cjk_zhou",
    "zhou": "cjk_zhou",
}

# Historical Spanish 19th-century orthographic surname cognates
_SPANISH_ARCHAIC_EQUIVALENCES: dict[str, str] = {
    "ximenez": "jimenez",
    "ximenes": "jimenez",
    "mexia": "mejia",
    "muxica": "mujica",
    "ybarra": "ibarra",
    "yniguez": "iniguez",
}

# Kunrei-shiki / Nihon-shiki -> Hepburn syllable conversions for Japanese romaji names
_JAPANESE_KUNREI_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sy([auo])"), r"sh\1"),
    (re.compile(r"ty([auo])"), r"ch\1"),
    (re.compile(r"zy([auo])"), r"j\1"),
    (re.compile(r"hu"), "fu"),
    (re.compile(r"zi"), "ji"),
    (re.compile(r"ti"), "chi"),
    (re.compile(r"(takahas|yosid|simiz|matubar|isikaw|nisimur|yamasyit)i"), r"\1hi"),
    (re.compile(r"si(ma|ta|ba|no|ro|ge|zu|na|nj)"), r"shi\1"),
    (re.compile(r"(taka|yama|mura|naka|hira|kawa|matsu|fuji)si\b"), r"\1shi"),
    (re.compile(r"(ma|ka|ta|mi|na|ko|ya|o)tu"), r"\1tsu"),
)

# High-frequency Western surnames where exact surname match carries reduced Bayes weight (Splink TF adjustment)
_HIGH_FREQUENCY_TOKENS = frozenset(
    {"john", "william", "james", "mary", "smith", "brown", "johnson", "jones", "murphy", "williams"}
)


@dataclass(frozen=True, slots=True)
class NormalizedPersonName:
    """Script- and culture-aware historical name decomposition without Soundex collapse."""

    raw_name: str
    ascii_folded: str
    tokens: tuple[str, ...]
    canonical_tokens: tuple[str, ...]
    order_invariant_key: str
    structural_permutations: frozenset[str]
    stripped_vocative_prefixes: tuple[str, ...]
    generational_suffix: str | None
    tradition_tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FellegiSunterScore:
    """Auditable probabilistic record-linkage result with log-likelihood waterfall breakdown."""

    total_log2_weight: float
    posterior_probability: float
    feature_waterfall: dict[str, float]
    feature_details: dict[str, Any]
    recommended_link_status: str


@dataclass(frozen=True, slots=True)
class PersonaClusteringResult:
    """Non-destructive correlation clustering outcome across `Entity` records."""

    clusters: dict[uuid.UUID, tuple[uuid.UUID, ...]]
    entity_to_cluster: dict[uuid.UUID, uuid.UUID]
    identity_assertions_written: int
    cannot_link_constraints_enforced: int


def _fold_diacritics_and_macrons(text: str) -> tuple[str, bool, bool]:
    """Fold Unicode diacritics & romaji macrons while tracking Spanish/Japanese diacritic provenance."""
    had_spanish_diacritic = any(ch in text for ch in "áéíóúÁÉÍÓÚñÑüÜ")
    had_japanese_macron = any(ch in text for ch in "ōūŌŪôû")

    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped, had_spanish_diacritic, had_japanese_macron


def _normalize_japanese_romaji_token(token: str, *, allow_kunrei: bool) -> tuple[str, bool]:
    if not allow_kunrei or len(token) < 3:
        return token, False
    out = token
    # Collapse long vowel digraphs in Hepburn variants (e.g., satou -> sato, oota -> ota, yuuki -> yuki)
    out = re.sub(r"([kstnhmyrwgzdbpjf])ou\b", r"\1o", out)
    out = re.sub(r"^oo([kstnhmyrwgzdbp])", r"o\1", out)
    out = re.sub(r"uu", "u", out)
    for pattern, repl in _JAPANESE_KUNREI_PATTERNS:
        out = pattern.sub(repl, out)
    return out, (out != token)


def _looks_japanese_romaji_context(tokens: Sequence[str], language_hint: str | None) -> bool:
    if language_hint and language_hint.lower().startswith("ja"):
        return True
    joined = " ".join(tokens)
    return bool(
        re.search(
            r"(?:syo|sya|syu|tya|tyo|zyo|huzi|matu|katu|korematu|korematsu|takahas|yamamoto|nakamura|fujita)",
            joined,
        )
    )


def normalize_historical_person_name(
    raw_name: str,
    *,
    language_hint: str | None = None,
) -> NormalizedPersonName:
    """Normalize Exclusion-era East Asian, Japanese Hepburn/Kunrei, Spanish, and Western names.

    Handles:
    1. Surname-first vs given-first order (`Wong Kim Ark` <-> `Kim Ark Wong`) and comma inversion (`Lum, Gong`).
    2. Cantonese/Taishanese/Wade-Giles/Postal/Pinyin variants (`Lee`/`Li`, `Chun`/`Chan`/`Chen`, `Wong`/`Huang`)
       and fused two-syllable given names (`Kim Ark` <-> `Kim-Ark` <-> `Kimark`), plus `Ah ` vocative stripping.
    3. Japanese Hepburn vs Kunrei-shiki/macron variants (`Shōji` <-> `Syozi` <-> `Shoji`, `Korematsu` <-> `Korematu`).
    4. Spanish acute accents, diaeresis, tilde (`Muñoz` <-> `Munoz`), and 19th-c. `x`/`j` orthography.
    5. Generational suffix preservation (`Jr.` vs `Sr.`) and zero Anglo `Soundex` surname collapse.
    """
    working = raw_name.strip()
    if "," in working:
        parts = [p.strip() for p in working.split(",", 1)]
        if len(parts) == 2 and parts[0] and parts[1]:
            # Check if second segment is purely a generational suffix ("Brown, John, Jr." vs "Takahashi, Shoji")
            right_clean = parts[1].rstrip(".").lower()
            if right_clean in _GENERATIONAL_SUFFIXES:
                working = f"{parts[0]} {right_clean}"
            else:
                working = f"{parts[1]} {parts[0]}"

    folded, had_es, had_ja_macron = _fold_diacritics_and_macrons(working)
    # Normalize Wade-Giles apostrophes/aspirates inside tokens (`Ch'en` -> `chen`, `Ts'ai` -> `tsai`)
    folded_clean = re.sub(r"([A-Za-z])['’]([A-Za-z])", r"\1\2", folded)
    # Split hyphens and punctuation into clean alphabetic tokens
    raw_tokens = [t.lower().strip(".") for t in re.findall(r"[A-Za-z0-9]+", folded_clean)]

    gen_suffix: str | None = None
    filtered_tokens: list[str] = []
    for tok in raw_tokens:
        if tok in _GENERATIONAL_SUFFIXES and gen_suffix is None and len(raw_tokens) >= 2:
            gen_suffix = tok
            continue
        if tok in _TITLES_TO_STRIP:
            continue
        filtered_tokens.append(tok)

    traditions: list[str] = []
    if had_es:
        traditions.append("spanish_diacritic_folded")
    if had_ja_macron:
        traditions.append("japanese_macron_folded")

    # Strip Exclusion-era Cantonese vocative/honorific prefix `Ah ` (e.g., `Ah Sing`, `Ah Wong`)
    # so `Ah Wong` and `Ah Lee` never falsely match on first name `"Ah"`.
    vocative_prefixes: list[str] = []
    if len(filtered_tokens) >= 2 and filtered_tokens[0] == "ah":
        vocative_prefixes.append("ah")
        filtered_tokens = filtered_tokens[1:]
        traditions.append("cantonese_ah_vocative_stripped")
    elif (
        len(filtered_tokens) >= 3
        and filtered_tokens[1] == "ah"
        and filtered_tokens[0] in _CJK_ROMANIZATION_EQUIVALENCES
    ):
        # e.g., `Wong Ah Sing` -> surname `Wong`, vocative `Ah`, given `Sing`
        vocative_prefixes.append("ah")
        filtered_tokens = [filtered_tokens[0], *filtered_tokens[2:]]
        traditions.append("cantonese_ah_vocative_stripped")

    is_ja = had_ja_macron or _looks_japanese_romaji_context(filtered_tokens, language_hint)

    canonical_tokens: list[str] = []
    cjk_hit = False
    ja_hit = False
    es_archaic_hit = False

    for tok in filtered_tokens:
        if tok in _SPANISH_ARCHAIC_EQUIVALENCES:
            canonical_tokens.append(_SPANISH_ARCHAIC_EQUIVALENCES[tok])
            es_archaic_hit = True
            continue
        if is_ja:
            ja_norm, changed = _normalize_japanese_romaji_token(tok, allow_kunrei=True)
            if changed:
                ja_hit = True
            canonical_tokens.append(ja_norm)
            continue
        if tok in _CJK_ROMANIZATION_EQUIVALENCES:
            canonical_tokens.append(_CJK_ROMANIZATION_EQUIVALENCES[tok])
            cjk_hit = True
            continue
        canonical_tokens.append(tok)

    if cjk_hit:
        traditions.append("chinese_cantonese_wadegiles_pinyin")
    if ja_hit or is_ja:
        traditions.append("japanese_hepburn_kunrei")
    if es_archaic_hit and "spanish_diacritic_folded" not in traditions:
        traditions.append("spanish_archaic_orthography")

    # Build Postel (2023) structural permutations for surname-first vs given-first & fused two-syllable given names
    # Example: `Wong Kim Ark` -> `cjk_huang kim ark`, `kim ark cjk_huang`, `cjk_huang kimark`, `kimark cjk_huang`
    def _strip_cjk_prefix(t: str) -> str:
        return t.removeprefix("cjk_")

    perms: set[str] = set()
    if canonical_tokens:
        perms.add(" ".join(canonical_tokens))
        perms.add(" ".join(sorted(canonical_tokens)))
        if len(canonical_tokens) == 2:
            a, b = canonical_tokens
            perms.add(f"{b} {a}")
        elif len(canonical_tokens) == 3:
            t0, t1, t2 = canonical_tokens
            # Case A: surname-first (t0 = surname, t1+t2 = 2-syllable given name)
            fused_12 = f"{_strip_cjk_prefix(t1)}{_strip_cjk_prefix(t2)}"
            perms.add(f"{t1} {t2} {t0}")
            perms.add(f"{t0} {fused_12}")
            perms.add(f"{fused_12} {t0}")
            # Case B: given-first (t0+t1 = 2-syllable given name, t2 = surname)
            fused_01 = f"{_strip_cjk_prefix(t0)}{_strip_cjk_prefix(t1)}"
            perms.add(f"{t2} {t0} {t1}")
            perms.add(f"{t2} {fused_01}")
            perms.add(f"{fused_01} {t2}")

    order_key = " ".join(sorted(canonical_tokens))
    return NormalizedPersonName(
        raw_name=raw_name,
        ascii_folded=folded.strip(),
        tokens=tuple(filtered_tokens),
        canonical_tokens=tuple(canonical_tokens),
        order_invariant_key=order_key,
        structural_permutations=frozenset(perms),
        stripped_vocative_prefixes=tuple(vocative_prefixes),
        generational_suffix=gen_suffix,
        tradition_tags=tuple(dict.fromkeys(traditions)),
    )


def jaro_winkler_similarity(s1: str, s2: str, *, prefix_weight: float = 0.1) -> float:
    """Deterministic Jaro-Winkler string similarity in `[0.0, 1.0]`."""
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0

    match_distance = max(len1, len2) // 2 - 1
    if match_distance < 0:
        match_distance = 0

    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0

    for i in range(len1):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = True
            s2_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1

    jaro = (
        (matches / len1)
        + (matches / len2)
        + ((matches - transpositions / 2.0) / matches)
    ) / 3.0

    prefix_len = 0
    for ch1, ch2 in zip(s1[:4], s2[:4], strict=False):
        if ch1 == ch2:
            prefix_len += 1
        else:
            break

    return min(1.0, jaro + prefix_len * prefix_weight * (1.0 - jaro))


def _compare_normalized_person_names(
    left: NormalizedPersonName,
    right: NormalizedPersonName,
) -> tuple[float, dict[str, Any]]:
    """Compute Fellegi-Sunter log2 Bayes weight and diagnostic details for two normalized names."""
    if (
        left.generational_suffix is not None
        and right.generational_suffix is not None
        and left.generational_suffix != right.generational_suffix
    ):
        return -18.0, {
            "match_level": "GENERATIONAL_SUFFIX_CONFLICT",
            "left_suffix": left.generational_suffix,
            "right_suffix": right.generational_suffix,
            "similarity": 0.0,
        }

    if not left.canonical_tokens or not right.canonical_tokens:
        return -5.0, {"match_level": "EMPTY_TOKENS", "similarity": 0.0}

    # Term-frequency discount for single-token mononyms or ultra-common Anglo names
    min_tok_count = min(len(left.canonical_tokens), len(right.canonical_tokens))
    all_high_freq = all(t in _HIGH_FREQUENCY_TOKENS for t in left.tokens) and all(
        t in _HIGH_FREQUENCY_TOKENS for t in right.tokens
    )

    # 1. Exact canonical sequence or structural permutation match (order inversion / fused given name)
    shared_perms = left.structural_permutations & right.structural_permutations
    if shared_perms:
        if min_tok_count == 1:
            weight = 1.60
            level = "SINGLE_TOKEN_MONONYM_MATCH"
        elif all_high_freq:
            weight = 3.80
            level = "EXACT_HIGH_FREQUENCY_NAME_MATCH"
        else:
            weight = 7.20
            level = (
                "EXACT_CANONICAL_MATCH"
                if left.canonical_tokens == right.canonical_tokens
                else "ORDER_OR_TRANSLITERATION_PERMUTATION_MATCH"
            )
        return weight, {
            "match_level": level,
            "matched_canonical_form": sorted(shared_perms)[0],
            "similarity": 1.0,
        }

    # 2. Best Jaro-Winkler similarity across structural permutations (preserving token order structure)
    best_jw = 0.0
    best_pair = ("", "")
    for lp in left.structural_permutations:
        for rp in right.structural_permutations:
            sim = jaro_winkler_similarity(lp, rp)
            if sim > best_jw:
                best_jw = sim
                best_pair = (lp, rp)

    token_overlap = set(left.canonical_tokens) & set(right.canonical_tokens)
    token_jaccard = len(token_overlap) / len(
        set(left.canonical_tokens) | set(right.canonical_tokens)
    )

    # Check if one is a vocative `Ah <Given>` or `<Surname>` subset of a full 2-3 syllable name
    is_subset = (
        len(token_overlap) >= 1
        and (
            set(left.canonical_tokens).issubset(set(right.canonical_tokens))
            or set(right.canonical_tokens).issubset(set(left.canonical_tokens))
        )
    )

    if best_jw >= 0.93 and token_jaccard >= 0.5:
        return 5.40, {
            "match_level": "HIGH_ORTHOGRAPHIC_SIMILARITY",
            "best_pair": best_pair,
            "similarity": round(best_jw, 4),
        }
    if is_subset and (left.stripped_vocative_prefixes or right.stripped_vocative_prefixes):
        return 2.80, {
            "match_level": "VOCATIVE_SUBSET_MATCH",
            "shared_tokens": sorted(token_overlap),
            "similarity": round(best_jw, 4),
        }
    if best_jw >= 0.86 and len(token_overlap) >= 1:
        return 2.40, {
            "match_level": "MODERATE_SIMILARITY_WITH_SHARED_TOKEN",
            "best_pair": best_pair,
            "similarity": round(best_jw, 4),
        }
    if len(token_overlap) >= 1 and min_tok_count >= 2:
        # Sharing ONLY a surname while given names clearly differ (e.g. `Wong Kim Ark` vs `Wong Ah Toy`)
        return -3.20, {
            "match_level": "SHARED_SURNAME_DIVERGENT_GIVEN_NAME",
            "shared_tokens": sorted(token_overlap),
            "similarity": round(best_jw, 4),
        }

    return -6.50, {
        "match_level": "DIVERGENT_NAMES",
        "best_pair": best_pair,
        "similarity": round(best_jw, 4),
    }


def _collect_entity_context(
    session: Session | None,
    entity: Entity,
) -> tuple[list[str], FuzzyTemporalBounds | None, set[uuid.UUID]]:
    aliases: list[str] = [entity.canonical_label]
    edtf_bounds_list: list[FuzzyTemporalBounds] = []
    places: set[uuid.UUID] = set()

    if session is None:
        return aliases, None, places

    alias_rows = session.scalars(
        select(EntityAlias).where(EntityAlias.entity_id == entity.id)
    ).all()
    for al in alias_rows:
        if al.name_variant not in aliases:
            aliases.append(al.name_variant)
        if al.valid_edtf:
            with contextlib.suppress(EDTFParseError):
                edtf_bounds_list.append(parse_edtf(al.valid_edtf))

    assertions = session.scalars(
        select(Assertion).where(Assertion.subject_entity_id == entity.id)
    ).all()
    for asrt in assertions:
        if asrt.place_id is not None:
            places.add(asrt.place_id)
        if asrt.current_revision_id is not None:
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            if rev is not None:
                with contextlib.suppress(EDTFParseError):
                    edtf_bounds_list.append(parse_edtf(rev.valid_edtf))

    if not edtf_bounds_list:
        return aliases, None, places

    # Envelope across all attested valid dates for this entity mention/referent
    min_s = min(b.min_start for b in edtf_bounds_list)
    max_s = max(b.max_start for b in edtf_bounds_list)
    min_e = min(b.min_end for b in edtf_bounds_list)
    max_e = max(b.max_end for b in edtf_bounds_list)
    first_b = edtf_bounds_list[0]
    merged_bounds = FuzzyTemporalBounds(
        raw_edtf=first_b.raw_edtf if len(edtf_bounds_list) == 1 else "envelope",
        min_start=min_s,
        max_start=min(max_s, max_e),
        min_end=max(min_s, min_e),
        max_end=max_e,
        precision=first_b.precision,
        set_semantics=first_b.set_semantics,
    )
    return aliases, merged_bounds, places


def _log2_odds_to_probability(log2_odds: float) -> float:
    if log2_odds >= 50.0:
        return 1.0
    if log2_odds <= -50.0:
        return 0.0
    return 1.0 / (1.0 + math.pow(2.0, -log2_odds))


def score_entity_pair(
    left: Entity,
    right: Entity,
    *,
    session: Session | None = None,
    left_aliases: Sequence[str] = (),
    right_aliases: Sequence[str] = (),
    left_edtf: str | None = None,
    right_edtf: str | None = None,
    left_place_ids: set[uuid.UUID] | None = None,
    right_place_ids: set[uuid.UUID] | None = None,
    prior_match_probability: float = 0.10,
    max_human_lifespan_years: float = 105.0,
) -> FellegiSunterScore:
    """Compute auditable Fellegi-Sunter log-likelihood match weights and posterior probability.

    Evaluates:
    - `entity_type` compatibility
    - `wikidata_qid` agreement or hard mismatch
    - `name_similarity` over Exclusion-era / multilingual normalized surface & alias forms
    - `temporal_compatibility` via EDTF Allen's Interval Algebra (enforcing hard `-30` bit penalty
      when `definitely_before` exceeds maximum plausible human lifespan!)
    - `place_cooccurrence` across anchored historical places
    """
    if not (0.0 < prior_match_probability < 1.0):
        raise ValueError("prior_match_probability must lie strictly in (0, 1).")

    db_left_names, db_left_bounds, db_left_places = _collect_entity_context(session, left)
    db_right_names, db_right_bounds, db_right_places = _collect_entity_context(session, right)

    all_left_names = list(dict.fromkeys([left.canonical_label, *left_aliases, *db_left_names]))
    all_right_names = list(dict.fromkeys([right.canonical_label, *right_aliases, *db_right_names]))

    bounds_l = parse_edtf(left_edtf) if left_edtf else db_left_bounds
    bounds_r = parse_edtf(right_edtf) if right_edtf else db_right_bounds

    places_l = set(left_place_ids) if left_place_ids is not None else db_left_places
    places_r = set(right_place_ids) if right_place_ids is not None else db_right_places

    prior_log2 = math.log2(prior_match_probability / (1.0 - prior_match_probability))
    waterfall: dict[str, float] = {"prior_log2_odds": round(prior_log2, 4)}
    details: dict[str, Any] = {}

    # 1. Entity Type weight
    if left.entity_type == right.entity_type:
        w_type = 1.50
        details["entity_type"] = left.entity_type
    else:
        w_type = -30.0
        details["entity_type"] = f"MISMATCH({left.entity_type} vs {right.entity_type})"
    waterfall["entity_type"] = w_type

    # 2. Wikidata Authority QID weight (if both carry external QIDs)
    w_qid = 0.0
    if left.wikidata_qid and right.wikidata_qid:
        if left.wikidata_qid == right.wikidata_qid and left.wikidata_qid != "Q000000000":
            w_qid = 10.0
            details["wikidata_qid"] = f"MATCH({left.wikidata_qid})"
        elif left.wikidata_qid != right.wikidata_qid:
            w_qid = -25.0
            details["wikidata_qid"] = f"CONFLICT({left.wikidata_qid} vs {right.wikidata_qid})"
    waterfall["wikidata_qid"] = w_qid

    # 3. Name similarity across all attested aliases
    is_person = left.entity_type == "PERSON" and right.entity_type == "PERSON"
    best_name_weight = -100.0
    best_name_detail: dict[str, Any] = {}

    if is_person:
        norm_lefts = [normalize_historical_person_name(n) for n in all_left_names]
        norm_rights = [normalize_historical_person_name(n) for n in all_right_names]
        for nl in norm_lefts:
            for nr in norm_rights:
                w_cand, det_cand = _compare_normalized_person_names(nl, nr)
                # Generational suffix conflict on canonical labels overrides optimistic alias match
                if det_cand.get("match_level") == "GENERATIONAL_SUFFIX_CONFLICT":
                    best_name_weight = w_cand
                    best_name_detail = det_cand
                    break
                if w_cand > best_name_weight:
                    best_name_weight = w_cand
                    best_name_detail = {
                        **det_cand,
                        "left_variant": nl.raw_name,
                        "right_variant": nr.raw_name,
                    }
            if best_name_detail.get("match_level") == "GENERATIONAL_SUFFIX_CONFLICT":
                break
    else:
        for nl_s in all_left_names:
            for nr_s in all_right_names:
                sim = jaro_winkler_similarity(nl_s.lower().strip(), nr_s.lower().strip())
                w_cand = 6.50 if sim >= 0.96 else (3.00 if sim >= 0.88 else -5.50)
                if w_cand > best_name_weight:
                    best_name_weight = w_cand
                    best_name_detail = {"similarity": round(sim, 4), "pair": (nl_s, nr_s)}

    waterfall["name_similarity"] = round(best_name_weight, 4)
    details["name_comparison"] = best_name_detail

    # 4. Temporal overlap & Allen compatibility (hard lifespan penalty for PERSON)
    w_temp = 0.0
    if bounds_l is not None and bounds_r is not None:
        if definitely_cooccurs(bounds_l, bounds_r):
            w_temp = 2.80
            details["temporal_allen"] = "DEFINITELY_COOCCURS"
        elif possibly_overlaps_or_cooccurs(bounds_l, bounds_r):
            w_temp = 2.20
            details["temporal_allen"] = "POSSIBLY_OVERLAPS"
        elif definitely_before(bounds_l, bounds_r) or definitely_before(bounds_r, bounds_l):
            gap_days = (
                (bounds_r.min_start - bounds_l.max_end)
                if definitely_before(bounds_l, bounds_r)
                else (bounds_l.min_start - bounds_r.max_end)
            )
            gap_years = gap_days / 365.2425
            details["temporal_allen"] = "DEFINITELY_DISJOINT"
            details["temporal_gap_years"] = round(gap_years, 2)

            if is_person and gap_years > max_human_lifespan_years:
                # Hard penalty: impossible for the same human being across >105 years
                w_temp = -30.0
                details["lifespan_violation"] = True
            elif is_person and gap_years > 75.0:
                w_temp = -8.50
            elif gap_years <= 15.0:
                w_temp = 1.40
            elif gap_years <= 45.0:
                w_temp = 0.30
            else:
                w_temp = -2.50
    waterfall["temporal_compatibility"] = round(w_temp, 4)

    # 5. Place co-occurrence
    w_place = 0.0
    if places_l and places_r:
        shared_places = places_l & places_r
        if shared_places:
            w_place = 2.80
            details["shared_place_ids"] = sorted(str(p) for p in shared_places)
        else:
            w_place = -0.60
            details["shared_place_ids"] = []
    waterfall["place_cooccurrence"] = round(w_place, 4)

    total_weight = w_type + w_qid + best_name_weight + w_temp + w_place
    total_log2_odds = prior_log2 + total_weight
    waterfall["total_log2_weight"] = round(total_weight, 4)
    waterfall["posterior_log2_odds"] = round(total_log2_odds, 4)

    posterior = _log2_odds_to_probability(total_log2_odds)

    if (
        w_type <= -20.0
        or w_qid <= -20.0
        or w_temp <= -20.0
        or best_name_detail.get("match_level") == "GENERATIONAL_SUFFIX_CONFLICT"
    ):
        status = CANNOT_LINK_IMPOSSIBLE
    elif posterior >= 0.95:
        status = STRICT_COREFERENCE
    elif posterior >= 0.75:
        status = PROBABLE_COREFERENCE
    elif posterior >= 0.35:
        status = AMBIGUOUS_CANDIDATE
    else:
        status = UNLINKED_NON_MATCH

    return FellegiSunterScore(
        total_log2_weight=round(total_weight, 6),
        posterior_probability=round(posterior, 6),
        feature_waterfall=waterfall,
        feature_details=details,
        recommended_link_status=status,
    )


def _canonical_pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if str(a) <= str(b) else (b, a)


def _deterministic_cluster_uuid(member_ids: Iterable[uuid.UUID]) -> uuid.UUID:
    anchor = sorted(str(m) for m in member_ids)[0]
    digest = hashlib.sha256(f"sonderance-persona-cluster:{anchor}".encode()).digest()
    raw = bytearray(digest[:16])
    raw[6] = (raw[6] & 0x0F) | 0x50  # RFC 4122 version 5 style deterministic cluster ID
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw))


def _upsert_identity_assertion(
    session: Session,
    *,
    left_id: uuid.UUID,
    right_id: uuid.UUID,
    link_status: str,
    weight: float | None,
    posterior: float | None,
    features: dict[str, Any],
    rationale: str,
) -> IdentityAssertion:
    c_left, c_right = _canonical_pair(left_id, right_id)
    existing = session.scalar(
        select(IdentityAssertion).where(
            (
                (IdentityAssertion.left_entity_id == c_left)
                & (IdentityAssertion.right_entity_id == c_right)
            )
            | (
                (IdentityAssertion.left_entity_id == c_right)
                & (IdentityAssertion.right_entity_id == c_left)
            )
        )
    )
    if existing is not None:
        # Never overwrite an explicit human/curated CANNOT_LINK_DISTINCT_HOMONYM constraint!
        if existing.link_status in _HARD_CANNOT_LINK_STATUSES:
            return existing
        existing.link_status = link_status
        existing.fellegi_sunter_weight = weight
        existing.posterior_probability = posterior
        existing.match_features_json = features
        existing.rationale = rationale
        session.flush()
        return existing

    row = IdentityAssertion(
        left_entity_id=c_left,
        right_entity_id=c_right,
        link_status=link_status,
        fellegi_sunter_weight=weight,
        posterior_probability=posterior,
        match_features_json=features,
        rationale=rationale,
    )
    session.add(row)
    session.flush()
    return row


def resolve_persona_clusters(
    session: Session,
    *,
    entities: Sequence[Entity] | None = None,
    cannot_link_pairs: Iterable[tuple[uuid.UUID, uuid.UUID]] = (),
    merge_threshold: float = 0.75,
    min_internal_pair_probability: float = 0.50,
    audit_candidate_threshold: float = 0.35,
    prior_match_probability: float = 0.10,
) -> PersonaClusteringResult:
    r"""Assign non-destructive `persona_cluster_id` views via Signed Correlation Clustering.

    Guarantees:
    1. Underlying `Entity` rows and `EntityAlias` surface forms are NEVER merged, overwritten, or deleted.
    2. Explicit `CANNOT_LINK_DISTINCT_HOMONYM` rows (in DB or `cannot_link_pairs`) act as $-\infty$
       signed edges: no cluster can ever contain two entities separated by a `CANNOT_LINK` constraint,
       eliminating transitive bridge-edge snowball collapse.
    3. Multi-node clusters must also maintain positive net signed correlation objective and
       minimum pairwise coherence `>= min_internal_pair_probability`.
    """
    if entities is None:
        target_entities = list(
            session.scalars(
                select(Entity).where(Entity.tombstoned_at.is_(None))
            ).all()
        )
    else:
        target_entities = list(entities)

    target_entities.sort(key=lambda e: str(e.id))
    entity_ids = {e.id for e in target_entities}

    # 1. Materialize & load all hard `CANNOT_LINK` constraints
    forbidden_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    written_count = 0

    for u_id, v_id in cannot_link_pairs:
        if u_id == v_id:
            continue
        pair = _canonical_pair(u_id, v_id)
        forbidden_pairs.add(pair)
        _upsert_identity_assertion(
            session,
            left_id=pair[0],
            right_id=pair[1],
            link_status=CANNOT_LINK_DISTINCT_HOMONYM,
            weight=-100.0,
            posterior=0.0,
            features={"constraint": CANNOT_LINK_DISTINCT_HOMONYM},
            rationale="Hard CANNOT_LINK_DISTINCT_HOMONYM constraint separating distinct homonyms.",
        )
        written_count += 1

    existing_assertions = session.scalars(select(IdentityAssertion)).all()
    for ia in existing_assertions:
        if (
            ia.link_status in _HARD_CANNOT_LINK_STATUSES
            and ia.left_entity_id in entity_ids
            and ia.right_entity_id in entity_ids
        ):
            forbidden_pairs.add(_canonical_pair(ia.left_entity_id, ia.right_entity_id))

    # 2. Score pairwise candidates within compatible entity_type blocks
    pair_scores: dict[tuple[uuid.UUID, uuid.UUID], FellegiSunterScore] = {}
    positive_edges: list[tuple[float, float, uuid.UUID, uuid.UUID]] = []

    n = len(target_entities)
    for i in range(n):
        e_i = target_entities[i]
        for j in range(i + 1, n):
            e_j = target_entities[j]
            if e_i.entity_type != e_j.entity_type:
                continue
            pair = _canonical_pair(e_i.id, e_j.id)
            score = score_entity_pair(
                e_i,
                e_j,
                session=session,
                prior_match_probability=prior_match_probability,
            )
            pair_scores[pair] = score

            if pair in forbidden_pairs:
                continue

            if score.recommended_link_status == CANNOT_LINK_IMPOSSIBLE:
                forbidden_pairs.add(pair)
                if score.feature_waterfall.get("name_similarity", -10.0) > 0.0:
                    _upsert_identity_assertion(
                        session,
                        left_id=pair[0],
                        right_id=pair[1],
                        link_status=CANNOT_LINK_IMPOSSIBLE,
                        weight=score.total_log2_weight,
                        posterior=score.posterior_probability,
                        features={
                            "waterfall": score.feature_waterfall,
                            "details": score.feature_details,
                        },
                        rationale=(
                            "Deterministic incompatibility (lifespan, generation suffix, or QID) "
                            "blocked homonym merge."
                        ),
                    )
                    written_count += 1
                continue

            if score.posterior_probability >= audit_candidate_threshold:
                _upsert_identity_assertion(
                    session,
                    left_id=pair[0],
                    right_id=pair[1],
                    link_status=score.recommended_link_status,
                    weight=score.total_log2_weight,
                    posterior=score.posterior_probability,
                    features={
                        "waterfall": score.feature_waterfall,
                        "details": score.feature_details,
                    },
                    rationale=(
                        f"Fellegi-Sunter linkage ({score.recommended_link_status}): "
                        f"posterior={score.posterior_probability:.4f}, log2_bf={score.total_log2_weight:.2f}."
                    ),
                )
                written_count += 1

            if score.posterior_probability >= merge_threshold:
                positive_edges.append(
                    (score.posterior_probability, score.total_log2_weight, pair[0], pair[1])
                )

    # 3. Signed Correlation Clustering (best-first agglomerative with hard CANNOT_LINK firewall)
    positive_edges.sort(
        key=lambda item: (-item[0], -item[1], str(item[2]), str(item[3]))
    )

    # Map each entity ID to its current mutable cluster set root index
    node_to_group: dict[uuid.UUID, int] = {e.id: idx for idx, e in enumerate(target_entities)}
    groups: dict[int, set[uuid.UUID]] = {
        idx: {e.id} for idx, e in enumerate(target_entities)
    }

    cannot_link_blocks = 0

    for _prob, _weight, u_id, v_id in positive_edges:
        g_u = node_to_group[u_id]
        g_v = node_to_group[v_id]
        if g_u == g_v:
            continue

        members_u = groups[g_u]
        members_v = groups[g_v]

        # Check hard CANNOT_LINK constraint across all cross-cluster pairs
        violates_cannot_link = False
        net_signed_gain = 0.0
        min_cross_prob = 1.0

        for x in members_u:
            for y in members_v:
                cp = _canonical_pair(x, y)
                if cp in forbidden_pairs:
                    violates_cannot_link = True
                    break
                sc = pair_scores.get(cp)
                p_xy = sc.posterior_probability if sc is not None else 0.0
                min_cross_prob = min(min_cross_prob, p_xy)
                net_signed_gain += p_xy - merge_threshold
            if violates_cannot_link:
                break

        if violates_cannot_link:
            cannot_link_blocks += 1
            continue

        # Anti-snowball coherence gate
        if net_signed_gain < 0.0 or min_cross_prob < min_internal_pair_probability:
            continue

        # Merge smaller group into canonical lower-indexed group
        keep_g, drop_g = (g_u, g_v) if g_u < g_v else (g_v, g_u)
        groups[keep_g].update(groups[drop_g])
        for moved_id in groups[drop_g]:
            node_to_group[moved_id] = keep_g
        del groups[drop_g]

    # Count direct forbidden pairs that remained cleanly separated even when no bridge was attempted
    enforced_constraints = sum(
        1
        for (a_id, b_id) in forbidden_pairs
        if a_id in node_to_group
        and b_id in node_to_group
        and node_to_group[a_id] != node_to_group[b_id]
    )

    # 4. Assign deterministic `persona_cluster_id` onto each `Entity` row without altering raw mentions
    id_to_entity = {e.id: e for e in target_entities}
    clusters_out: dict[uuid.UUID, tuple[uuid.UUID, ...]] = {}
    entity_to_cluster: dict[uuid.UUID, uuid.UUID] = {}

    for member_set in groups.values():
        ordered_members = tuple(sorted(member_set, key=lambda u: str(u)))
        cluster_uuid = _deterministic_cluster_uuid(ordered_members)
        clusters_out[cluster_uuid] = ordered_members
        for mid in ordered_members:
            id_to_entity[mid].persona_cluster_id = cluster_uuid
            entity_to_cluster[mid] = cluster_uuid

    session.flush()
    return PersonaClusteringResult(
        clusters=clusters_out,
        entity_to_cluster=entity_to_cluster,
        identity_assertions_written=written_count,
        cannot_link_constraints_enforced=max(enforced_constraints, cannot_link_blocks),
    )
