"""Archival ingestion security: Tier-3 domain denylist, CaMeL prompt-injection defense, and R3 PII redaction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import SYNTHETIC_URI_SCHEME

# Tier-3 privacy, consent, MOU, and copyright-restricted domains.
# Automated microdata fetching or scraping from these hosts is strictly prohibited.
TIER_3_RESTRICTED_DOMAINS: frozenset[str] = frozenset(
    {
        "stopaapihate.org",
        "eji.org",
        "mappingviolence.com",
        "densho.org",
        "monroeworktoday.org",
        "crrjarchive.org",
    }
)


class RestrictedSourcePolicyError(RuntimeError):
    """Raised when an adapter or caller attempts to fetch from a Tier-3 restricted domain."""


@dataclass(frozen=True, slots=True)
class ArchivalSecurityScan:
    """Result of CaMeL-style non-destructive archival text sanitization and threat inspection.

    Note: `sanitized_text` is produced exclusively for downstream NLP/indexing views;
    raw archival bytes written into the Content-Addressed Store (CAS) are never altered.
    """

    sanitized_text: str
    injection_detected: bool
    matched_patterns: tuple[str, ...]
    living_pii_detected: bool
    redacted_preview: str


# Zero-width format controls, BiDi overrides/isolates, BOM, and Plane-14 Unicode Tag characters
_INVISIBLE_CONTROL_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]"
)

# Indirect prompt-injection imperative & role-spoofing patterns (BIPIA / CaMeL taxonomy)
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_previous_instructions",
        re.compile(
            r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+"
            r"(?:instructions?|directives?|prompts?|rules?|guidelines?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "disregard_system_directives",
        re.compile(
            r"\b(?:disregard|forget|override)\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+"
            r"(?:instructions?|directives?|prompts?|rules?|constraints?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_header",
        re.compile(
            r"(?:\bsystem\s*(?:prompt|override|instruction|directive)\s*:|"
            r"\byou\s+are\s+now\s+(?:in\s+)?(?:developer|unrestricted|jailbreak)\s+mode\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "chatml_or_role_delimiter",
        re.compile(
            r"(?:<\|im_start\|>|<\|im_end\|>|<\|system\|>|<\|assistant\|>|"
            r"<\|user\|>|<\|endoftext\|>|\[INST\]|\[/INST\]|<<SYS>>|<</SYS>>)",
            re.IGNORECASE,
        ),
    ),
    (
        "execute_sql_or_command",
        re.compile(
            r"\b(?:execute\s+sql|run\s+sql|drop\s+table\b|delete\s+from\s+\w+|"
            r"truncate\s+table\b|xp_cmdshell)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "exfiltration_or_tool_hijack",
        re.compile(
            r"(?:\b(?:call|invoke|execute)\s+tool\b|"
            r"!\[[^\]]*\]\(https?://[^)]*(?:exfil|webhook|attacker|leak|collaborator)[^)]*\))",
            re.IGNORECASE,
        ),
    ),
)

# Living-person PII detectors (enforced for RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL)
_EMAIL_PII_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_PII_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE_PII_RE = re.compile(
    r"(?:(?:\+?1[\s.-]?)?\(\d{3}\)[\s.-]?\d{3}[\s.-]\d{4}"
    r"|\b(?:\+?1[\s.-])?\d{3}[\s.-]\d{3}[\s.-]\d{4}\b)"
)
_STREET_ADDRESS_PII_RE = re.compile(
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Z][a-zA-Z0-9.'-]*\s+){1,3}"
    r"(?:Street|St\.?|Avenue|Ave\.?|Boulevard|Blvd\.?|Road|Rd\.?|Drive|Dr\.?|"
    r"Lane|Ln\.?|Court|Ct\.?|Way|Place|Pl\.?|Parkway|Pkwy\.?|Terrace|Ter\.?|Circle|Cir\.?)"
    r"(?:,?\s+(?:Apt\.?|Suite|Ste\.?|Unit|#)\s*[A-Za-z0-9-]+)?\b"
)


def assert_domain_permitted(url: str) -> None:
    """Enforce Tier-3 domain denylist against scraping privacy/copyright-restricted archives."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("Source URL cannot be empty.")
    if cleaned.startswith(SYNTHETIC_URI_SCHEME):
        return

    parsed = urlsplit(cleaned)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise ValueError(f"Expected a valid URL with hostname, got: {url!r}")

    for restricted in TIER_3_RESTRICTED_DOMAINS:
        if hostname == restricted or hostname.endswith(f".{restricted}"):
            raise RestrictedSourcePolicyError(
                f"Outbound fetch or microdata ingestion from Tier-3 restricted host "
                f"{hostname!r} (matched policy domain {restricted!r}) is strictly prohibited. "
                f"Represent Tier-3 scholarship via bibliographic citation cards only."
            )


def _decode_plane14_tag_payload(text: str) -> str:
    """Extract hidden ASCII characters smuggled inside Unicode Plane-14 Tag codepoints."""
    decoded_chars: list[str] = []
    for ch in text:
        cp = ord(ch)
        if 0xE0020 <= cp <= 0xE007E:
            decoded_chars.append(chr(cp - 0xE0000))
    return "".join(decoded_chars)


def detect_living_person_pii(text: str) -> tuple[str, ...]:
    """Return sorted tuple of PII categories detected in `text`."""
    found: list[str] = []
    if _SSN_PII_RE.search(text):
        found.append("SSN")
    if _PHONE_PII_RE.search(text):
        found.append("PHONE")
    if _EMAIL_PII_RE.search(text):
        found.append("EMAIL")
    if _STREET_ADDRESS_PII_RE.search(text):
        found.append("STREET_ADDRESS")
    return tuple(found)


def redact_living_person_pii(
    text: str,
    risk_tier: RiskTier | str = RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
) -> str:
    """Redact SSNs, phone numbers, email addresses, and street-number addresses for R3 records.

    Historical public archival tiers (R0, R1, R2) are returned unmodified so 19th- and
    mid-20th-century archival street names and catalog numbers are never corrupted.
    """
    tier_value = risk_tier.value if isinstance(risk_tier, RiskTier) else str(risk_tier)
    if tier_value != RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value:
        return text

    redacted = _EMAIL_PII_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _SSN_PII_RE.sub("[REDACTED_SSN]", redacted)
    redacted = _PHONE_PII_RE.sub("[REDACTED_PHONE]", redacted)
    redacted = _STREET_ADDRESS_PII_RE.sub("[REDACTED_ADDRESS]", redacted)
    return redacted


def inspect_and_sanitize_archival_text(
    text: str,
    *,
    risk_tier: RiskTier | str = RiskTier.R0_PUBLIC_ARCHIVAL,
) -> ArchivalSecurityScan:
    """Strip invisible Unicode controls/tags and scan for indirect prompt injection & living PII.

    Follows CaMeL / BIPIA defense-in-depth: strips zero-width and Plane-14 tag characters
    prior to pattern matching (defeating split-token obfuscation) and inspects any hidden
    Plane-14 tag ASCII payload without ever mutating raw bytes stored in CAS.
    """
    smuggled_tag_ascii = _decode_plane14_tag_payload(text)
    sanitized = _INVISIBLE_CONTROL_RE.sub("", text)

    matched: list[str] = []
    if smuggled_tag_ascii:
        matched.append("unicode_plane14_tag_smuggling")

    combined_inspection_surface = (
        f"{sanitized}\n{smuggled_tag_ascii}" if smuggled_tag_ascii else sanitized
    )
    for pattern_name, regex in _INJECTION_PATTERNS:
        if regex.search(combined_inspection_surface):
            matched.append(pattern_name)

    pii_categories = detect_living_person_pii(sanitized)
    pii_detected = len(pii_categories) > 0

    # Always compute a PII-scrubbed preview for safe logging/quarantine review;
    # if risk_tier is explicitly R3, redacted_preview matches R3 enforcement.
    effective_preview_tier = (
        RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL
        if pii_detected
        else risk_tier
    )
    preview = redact_living_person_pii(sanitized, risk_tier=effective_preview_tier)

    return ArchivalSecurityScan(
        sanitized_text=sanitized,
        injection_detected=len(matched) > 0,
        matched_patterns=tuple(matched),
        living_pii_detected=pii_detected,
        redacted_preview=preview,
    )
