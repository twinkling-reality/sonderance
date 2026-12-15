"""Deterministic modality lexicons, query normalization, and template prose sanitizers."""

from __future__ import annotations

import re
import unicodedata

from sonderance.ingestion.security import redact_living_person_pii
from sonderance.kernel.epistemic import EvidentiaryStatus, RiskTier
from sonderance.understanding.contracts import EpistemicBadge, FailedGateCode

_FORECAST_KEYWORDS = (
    "forecast",
    "predict",
    "projection",
    "project ",
    "2027",
    "2028",
    "2029",
    "2030",
    "2031",
    "2032",
    "future",
    "horizon",
    "abstain",
    "abstention",
)

_STATISTICAL_KEYWORDS = (
    "causal",
    "regression",
    "difference-in-differences",
    "diff-in-diff",
    "staggered did",
    "synthetic did",
    "sdid",
    "did estimator",
    "did regression",
    "did model",
    "did panel",
    "did analysis",
    "econometric",
    "treatment",
    " att ",
    "att(",
    "elasticity",
    "rate per",
    "panel",
    "estimator",
    "shrinkage",
    "empirical bayes",
    "clayton-kaldor",
    "clayton kaldor",
    "bym2",
    "icar",
    "discontinuity",
    "manski",
    "partial identification",
    "partial-identification",
    "partial_id",
    "callaway",
    "sant'anna",
    "santanna",
    "staggered",
    "pelt",
    "structural break",
    "measurement break",
    "changepoint",
    "change point",
    "capture-recapture",
    "capture recapture",
    "dark figure",
    "hrdag",
    " mse ",
    " bma ",
    "bayesian model averaging",
    "hawkes",
    "contagion",
    "self-exciting",
    "reporting shock",
    "temporal clustering",
    "duncan-davis",
    "duncan davis",
    "ecological bounds",
    "e-value",
    "rosenbaum",
    "numbers drop",
    "counts drop",
    "drop in 2021",
    "dropped in 2021",
    "reporting drop",
    "reporting gap",
    "underreport",
    "nibrs",
)

_STATISTICAL_POLICY_ENTITY_MARKERS = (
    "statistical policy",
    "statistical directive",
    "statistical category",
    "statistical standard",
    "directive 15",
    "directive no. 15",
    "spd 15",
    "2024-06469",
    "89 fr 22182",
    "62 fr 58782",
)

_DID_UPPER_RE = re.compile(r"\b(?:DiD|DID)\b")

_DISPUTE_KEYWORDS = (
    "dispute",
    "contested",
    "contradict",
    "conflicting",
    "disagree",
    "competing",
    "versus",
    " vs ",
    "vs.",
    "debate",
)

_RELATIONAL_KEYWORDS = (
    "relationship",
    "network",
    "subgraph",
    "lineage",
    "connected",
    "connection",
    "connect ",
    "connects",
    "continuity",
    "hops",
    "pathway",
    "precedent",
    "case citation",
    "court citation",
    "citation graph",
    "cites",
)

_SPATIAL_KEYWORDS = (
    "map",
    "spatial",
    "geography",
    "geographic",
    "boundary",
    "polygon",
    "choropleth",
    "territory",
    "county",
    "where",
    "location",
    "redlining",
    "holc",
    "tract",
    "moran",
    "lisa",
    "autocorrelation",
    "spatial clustering",
)

_WORD_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

_ENTITY_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "of",
        "in",
        "on",
        "and",
        "or",
        "for",
        "to",
        "a",
        "an",
        "what",
        "is",
        "are",
        "was",
        "were",
        "about",
        "show",
        "tell",
        "me",
        "case",
        "status",
        "history",
        "timeline",
        "how",
        "why",
        "legal",
        "current",
        "with",
        "from",
        "by",
        "at",
        "as",
        "be",
        "this",
        "that",
        "who",
        "when",
        "where",
        "which",
    }
)

_ANALYTICAL_ESTIMATOR_FAMILIES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("empirical bayes", "clayton", "kaldor", "shrinkage", " eb "),
        ("eb shrinkage", "empirical bayes", "clayton", "kaldor", "shrinkage"),
    ),
    (
        ("bym2", "icar", "spatial eb", "spatial empirical bayes"),
        ("bym2", "icar", "spatial eb"),
    ),
    (
        ("moran", "lisa", "autocorrelation", "spatial clustering", "hotspot"),
        ("moran", "lisa", "spatial autocorrelation", "spatial clustering", "autocorrelation"),
    ),
    (
        (
            "pelt",
            "structural break",
            "measurement break",
            "changepoint",
            "change point",
            "break",
            "numbers drop",
            "counts drop",
            "drop in 2021",
            "dropped in 2021",
            "reporting drop",
            "nibrs",
        ),
        ("pelt", "structural break", "changepoint"),
    ),
    (
        ("manski", "partial identification", "partial id", "bounds", "underreporting", "reporting gap"),
        ("manski", "partial id", "partial identification", "partial bounds", "bounds"),
    ),
    (
        (
            "callaway",
            "sant anna",
            "santanna",
            "staggered",
            "difference in differences",
            "diff in diff",
            "doubly robust",
            "dr did",
        ),
        ("callaway", "sant anna", "santanna", " did ", "staggered", "doubly robust"),
    ),
    (
        ("synthetic did", "sdid", "arkhangelsky", "e value", "rosenbaum"),
        ("synthetic did", "sdid", "arkhangelsky", "e value", "rosenbaum"),
    ),
    (
        (
            " mse ",
            "multiple systems",
            "capture recapture",
            "capture",
            "dark figure",
            "hrdag",
            "chapman",
            "fienberg",
            " bma ",
            "bayesian model averaging",
            "4 list",
            "four list",
        ),
        (" mse ", "capture", "dark figure", "hrdag", "chapman", "fienberg", "completeness", "bma", "4list"),
    ),
    (
        ("hawkes", "contagion", "self exciting", "reporting shock", "temporal clustering"),
        ("hawkes", "contagion", "shock falsification", "reporting shock"),
    ),
    (
        ("duncan davis", "ecological bounds", "robinson 1950", "2x2 ecological"),
        ("duncan davis", "ecological bounds"),
    ),
)

_ANALYTICAL_DOMAIN_MARKERS: tuple[tuple[str, ...], ...] = (
    ("new york", " ny ", "62 county", "62 counties", "dcjs"),
    ("nyc", "nypd", "borough", "brooklyn", "manhattan", "queens", "bronx"),
    ("national", "fbi", "ncvs", "bjs", "nibrs", "2021"),
    ("california", " ca ", "ca doj", "openjustice", "300 month"),
    ("tulsa", "rock springs", "elaine", "rosewood", "massacre"),
    ("state", "audit", "mandate", "statute"),
    ("catalog", "multi scale", "multiscale", "completeness"),
)

# Deterministic everyday general-reader shorthand -> canonical label substring expansions
_EVERYDAY_ENTITY_SHORTHAND_MAP: tuple[tuple[str, str], ...] = (
    ("brown v. board", "brown v. board of education"),
    ("brown v board", "brown v. board of education"),
    ("yick wo", "yick wo v. hopkins"),
    ("wong kim ark", "united states v. wong kim ark"),
    ("gong lum", "gong lum v. rice"),
    ("mendez v. westminster", "mendez v. westminster"),
    ("korematsu", "korematsu v. united states"),
    ("hirabayashi", "hirabayashi v. united states"),
    ("shelley v. kraemer", "shelley v. kraemer"),
    ("jacky liang", "jie cai 'jacky' liang"),
    ("vincent chin", "vincent chin"),
    ("vicha ratanapakdee", "vicha ratanapakdee"),
    ("michelle go", "michelle alyssa go"),
    ("half moon bay", "half moon bay"),
    ("monterey park", "monterey park"),
    ("culver city", "culver city"),
)

_FORECAST_NYC_QUERY_MARKERS: tuple[str, ...] = (
    " nyc ",
    " nypd ",
    " new york city ",
    " brooklyn ",
    " kings county ",
    " manhattan ",
    " queens ",
    " bronx ",
    " staten island ",
    " borough ",
    " boroughs ",
    " five borough ",
    " jacky liang ",
    " jie cai ",
    " michelle go ",
    " michelle alyssa go ",
    " yao pan ma ",
    " christina yuna lee ",
    " guiying ma ",
)

_FORECAST_NYC_RECORD_MARKERS: tuple[str, ...] = (
    " nyc ",
    " nypd ",
    " new york city ",
    " five borough ",
    " 5 borough ",
    " borough ",
    " brooklyn ",
)

_FORECAST_NY_STATE_QUERY_MARKERS: tuple[str, ...] = (
    " new york state ",
    " ny state ",
    " ny dcjs ",
    " dcjs ",
    " 62 county ",
    " 62 counties ",
    " sixty two county ",
    " sixty two counties ",
    " new york county ",
    " new york counties ",
    " buffalo ",
    " erie county ",
)

_FORECAST_NY_DCJS_RECORD_MARKERS: tuple[str, ...] = (
    " dcjs ",
    " ny state ",
    " new york state ",
    " 62 county ",
    " 62 counties ",
)

_FORECAST_SURVEY_QUERY_MARKERS: tuple[str, ...] = (
    " bjs ",
    " ncvs ",
    " victimization survey ",
    " household survey ",
    " household probability ",
    " audited survey ",
    " probability sample ",
    " calibrated quantile ",
    " quantile ",
    " calibrated forecast ",
    " survey ",
    " household ",
)

_FORECAST_EXPLICIT_SURVEY_TOKENS: tuple[str, ...] = (
    " ncvs ",
    " bjs ",
    " survey ",
    " household ",
)

_FORECAST_POLICE_ADMIN_QUERY_MARKERS: tuple[str, ...] = (
    " fbi ",
    " ucr ",
    " nibrs ",
    " cde ",
    " police ",
    " law enforcement ",
    " administrative ",
    " hate crime ",
    " hate crimes ",
    " bias incident ",
    " bias incidents ",
    " crime count ",
    " crime counts ",
    " incident count ",
    " incident counts ",
    " nypd ",
    " dcjs ",
)

_FORECAST_NATIONAL_FBI_MARKERS: tuple[str, ...] = (
    " fbi ",
    " ucr ",
    " nibrs ",
    " cde ",
    " national ",
    " united states ",
)

_EXPLICIT_ENTITY_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "100k",
        "abstain",
        "abstention",
        "across",
        "act",
        "administrative",
        "after",
        "against",
        "american",
        "americans",
        "analysis",
        "analyze",
        "anchored",
        "annual",
        "anti",
        "arab",
        "archival",
        "archive",
        "asian",
        "assault",
        "atlanta",
        "attack",
        "attribution",
        "audit",
        "audited",
        "autocorrelation",
        "bayes",
        "bayesian",
        "before",
        "between",
        "bias",
        "bill",
        "binomial",
        "bjs",
        "black",
        "borough",
        "boroughs",
        "bounds",
        "break",
        "breaks",
        "bronx",
        "brooklyn",
        "buffalo",
        "calibrated",
        "california",
        "callaway",
        "capita",
        "capture",
        "case",
        "cases",
        "causal",
        "census",
        "changepoint",
        "changepoints",
        "check",
        "chinatown",
        "chinese",
        "city",
        "civil",
        "classification",
        "clustering",
        "compare",
        "comparison",
        "completeness",
        "confidence",
        "connect",
        "connected",
        "connection",
        "connections",
        "connects",
        "contemporary",
        "contested",
        "corona",
        "count",
        "counties",
        "counts",
        "county",
        "court",
        "coverage",
        "credible",
        "crime",
        "crimes",
        "daily",
        "dark",
        "data",
        "dataset",
        "dcjs",
        "decennial",
        "denominator",
        "denominators",
        "detroit",
        "did",
        "directive",
        "disposition",
        "dispute",
        "disputed",
        "doj",
        "draft",
        "during",
        "east",
        "econometric",
        "effect",
        "effects",
        "elder",
        "empirical",
        "enforcement",
        "enhancement",
        "estimate",
        "estimates",
        "estimation",
        "estimator",
        "estimators",
        "examine",
        "explain",
        "fatal",
        "fbi",
        "federal",
        "figure",
        "filipino",
        "forecast",
        "francisco",
        "future",
        "gamma",
        "georgia",
        "grounded",
        "harlem",
        "hate",
        "hispanic",
        "historical",
        "homicide",
        "horizon",
        "household",
        "hrdag",
        "identification",
        "immigrant",
        "immigrants",
        "impact",
        "incident",
        "incidents",
        "inspect",
        "interval",
        "intervals",
        "island",
        "japanese",
        "jewish",
        "killing",
        "kings",
        "korean",
        "latino",
        "law",
        "linear",
        "lisa",
        "lookup",
        "manhattan",
        "manski",
        "mar",
        "massacre",
        "mcar",
        "measurement",
        "michigan",
        "missingness",
        "mnar",
        "model",
        "modeling",
        "models",
        "modern",
        "monthly",
        "moran",
        "motive",
        "mse",
        "murder",
        "national",
        "ncvs",
        "negative",
        "new",
        "nibrs",
        "non",
        "nonlinear",
        "north",
        "nyc",
        "nypd",
        "observed",
        "official",
        "omb",
        "order",
        "oregon",
        "over",
        "overview",
        "panel",
        "partial",
        "pelt",
        "per",
        "period",
        "periods",
        "pittsburgh",
        "poisson",
        "police",
        "policy",
        "population",
        "predict",
        "probabilistic",
        "probability",
        "proceedings",
        "profile",
        "profiles",
        "projection",
        "provisional",
        "public",
        "published",
        "quantile",
        "quarterly",
        "queens",
        "query",
        "question",
        "rate",
        "rates",
        "recapture",
        "recent",
        "record",
        "recorded",
        "records",
        "reform",
        "regime",
        "regimes",
        "regression",
        "related",
        "report",
        "reported",
        "reporting",
        "reports",
        "rights",
        "riot",
        "san",
        "santanna",
        "search",
        "series",
        "shooting",
        "shrinkage",
        "sikh",
        "small",
        "south",
        "spatial",
        "square",
        "staggered",
        "state",
        "staten",
        "states",
        "statistical",
        "statistics",
        "statute",
        "statutory",
        "street",
        "structural",
        "subway",
        "summary",
        "survey",
        "taxonomy",
        "texas",
        "thai",
        "times",
        "total",
        "totals",
        "transit",
        "trend",
        "trends",
        "trial",
        "ucr",
        "unanchored",
        "under",
        "underreporting",
        "united",
        "unobserved",
        "unreported",
        "unverified",
        "verified",
        "versus",
        "victimization",
        "violence",
        "weekly",
        "west",
        "within",
        "wyoming",
        "york",
    }
)

_CASE_NYC_UNAMBIGUOUS_MARKERS: tuple[str, ...] = (
    " brooklyn ",
    " kings county ",
    " manhattan ",
    " queens ",
    " bronx ",
    " staten island ",
    " new york city ",
    " nyc ",
    " times square ",
    " east harlem ",
    " borough park ",
    " d train ",
    " lower manhattan ",
    " new york county ",
)

_CASE_NYC_CONTEXTUAL_MARKERS: tuple[str, ...] = (
    " chinatown ",
    " corona ",
    " subway ",
)

_CASE_NY_STATE_MARKERS: tuple[str, ...] = (
    " new york ",
    " new york state ",
    " buffalo ",
    " erie county ",
)

_NYC_REGIONAL_ANALYSIS_KEYS: tuple[str, ...] = (
    "nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024",
    "nyc_nypd_borough_pelt_breaks_2019_2025",
)

_NY_STATE_REGIONAL_ANALYSIS_KEYS: tuple[str, ...] = (
    "ny_62_county_clayton_kaldor_eb_shrinkage_2024",
)


def _has_non_latin(text: str) -> bool:
    """Return True if `text` contains characters outside Basic Latin and Latin Extended blocks."""
    return any(ord(ch) > 0x024F for ch in text)


def _fold_token(token: str) -> str:
    """Normalize token deterministically; strip Latin combining marks while preserving non-Latin scripts."""
    nfc = unicodedata.normalize("NFC", token).lower()
    if _has_non_latin(nfc):
        return nfc
    decomposed = unicodedata.normalize("NFKD", nfc)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _tokenize_query_text(text: str, *, filter_stopwords: bool = True) -> list[str]:
    """Deterministically tokenize Unicode text into lowercased, folded discriminative word tokens."""
    tokens: list[str] = []
    for raw in _WORD_TOKEN_RE.findall(text):
        tok = _fold_token(raw)
        if len(tok) < 2:
            continue
        if filter_stopwords and tok in _ENTITY_QUERY_STOPWORDS:
            continue
        tokens.append(tok)
    return tokens


def _phrase_in_text(phrase: str, haystack: str) -> bool:
    """Check whether `phrase` matches inside `haystack` with word boundaries for Latin scripts."""
    if not phrase:
        return False
    if _has_non_latin(phrase):
        return phrase in haystack
    left = r"(?<!\w)" if phrase[0].isalnum() else ""
    right = r"(?!\w)" if phrase[-1].isalnum() else ""
    return re.search(f"{left}{re.escape(phrase)}{right}", haystack) is not None


def _normalize_analytical_haystack(text: str) -> str:
    """Normalize punctuation, underscores, hyphens, and apostrophes for analytical run matching."""
    folded = _fold_token(text) if not _has_non_latin(text) else unicodedata.normalize("NFC", text).lower()
    cleaned = re.sub(r"[_'\u2019\-/.,;:()]+", " ", folded)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return f" {cleaned} "


def _sanitize_template_prose(text: str, *, redact_r3_pii: bool = False) -> str:
    """Escape mustache delimiters and optionally enforce R3 PII redaction on grounded prose."""
    cleaned = text.strip()
    if redact_r3_pii:
        cleaned = redact_living_person_pii(
            cleaned, risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL
        )
    return cleaned.replace("{{", "{ {").replace("}}", "} }")


def _normalize_failed_gate(code: str | None) -> FailedGateCode:
    if code in {
        "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
        "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK",
        "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK",
        "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION",
        "GATE_5_PARTIAL_IDENTIFICATION_ONLY",
    }:
        return code  # type: ignore[return-value]
    upper = (code or "").upper()
    if "PERFORMATIV" in upper or "GATE_2" in upper or "HARM" in upper:
        return "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK"
    if "REGIME" in upper or "TAXONOMY" in upper or "GATE_3" in upper:
        return "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK"
    if "CALIBRAT" in upper or "BACKTEST" in upper or "GATE_4" in upper:
        return "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION"
    if "PARTIAL" in upper or "MANSKI" in upper or "GATE_5" in upper:
        return "GATE_5_PARTIAL_IDENTIFICATION_ONLY"
    return "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"


def _badge_for_evidentiary_status(status: str) -> EpistemicBadge:
    if status in {
        EvidentiaryStatus.CORROBORATED_MULTI_SOURCE.value,
        EvidentiaryStatus.HISTORICAL_CONSENSUS.value,
        EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS.value,
    }:
        return EpistemicBadge.CORROBORATED
    if status == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value:
        return EpistemicBadge.CONTESTED
    return EpistemicBadge.SINGLE_SOURCE_PROVISIONAL

