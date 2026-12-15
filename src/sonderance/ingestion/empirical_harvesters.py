"""Live Tier-1 Empirical Open-Data Harvesters & Primary-Source Registries.

Executes governed, zero-PII live harvests against official federal, state, municipal,
and CC0 scholarly open-data endpoints — replacing all formula-generated or hand-compiled
panels with cryptographically attested (`HarvestReceipt` SHA-256) Parquet sidecars:

1. FBI Crime Data Explorer (CDE) 50-State + D.C. + National Hate Crime Longitudinal API
   (`https://cde.ucr.cjis.gov/LATEST/hate-crime/{national|state/ST}`, 1991-2025),
   paired with primary-source verified state hate-crime reporting & modernization statutes.
2. Bureau of Justice Statistics (BJS) National Crime Victimization Survey (NCVS) SODA2 API
   (`https://api.ojp.gov/bjsdataset/v1/gcuy-rt5g.json`, 1995-2024) with exact Taylor-
   linearized stratified-PSU standard errors (`pseudostratum`, `secucode`, `wgtviccy`),
   paired with official BJS NCJ 300954 Table 1 & Appendix Table 5 (2005-2019).
3. California DOJ OpenJustice Hate Crimes (2001-2025, 58 counties + 300-month series)
   and Hate Crime Prosecution Survey (2004-2025, county DA charging-vs-conviction funnel).
4. Los Angeles LAPD NIBRS Hate Crimes (`data.lacity.org/resource/k7nn-b2ep.json`) and
   Washington, D.C. MPD Bias-Related Crimes (`maps2.dcgis.dc.gov/.../MapServer/7`).
5. OSF Historical U.S. Sundown Towns Census Linkage (`osf.io/fh7r6`, CC0 1.0, 2025).
"""

from __future__ import annotations

import csv
import hashlib
import io
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import httpx

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import ArchivalUpstreamError
from sonderance.ingestion.adapters.bjs_ncvs import (
    compute_ncvs_complex_survey_estimates,
    validate_and_normalize_ncvs_row,
)
from sonderance.ingestion.harvester import HarvestReceipt, _execute_governed_get
from sonderance.ingestion.security import assert_domain_permitted

__all__ = [
    "BJS_NCJ300954_HATE_CRIME_TABLE_2005_2019",
    "BJS_NCVS_SODA2_URL",
    "CA_DOJ_HATE_CRIMES_CSV_URL",
    "CA_DOJ_PROSECUTION_SURVEY_CSV_URL",
    "DC_MPD_BIAS_CRIMES_ARCGIS_URL",
    "FBI_CDE_HATE_CRIME_BASE_URL",
    "LAPD_NIBRS_SODA_URL",
    "OSF_SUNDOWN_TOWNS_CSV_URL",
    "STATE_HATE_CRIME_REPORTING_STATUTES_REGISTRY",
    "US_51_STATE_METADATA",
    "harvest_bjs_ncvs_annual_complex_survey_panel",
    "harvest_ca_doj_openjustice_hate_crimes",
    "harvest_fbi_cde_hate_crime_longitudinal",
    "harvest_lapd_and_dc_mpd_bias_panels",
    "harvest_osf_historical_sundown_towns",
]

FBI_CDE_HATE_CRIME_BASE_URL: str = "https://cde.ucr.cjis.gov/LATEST/hate-crime"
BJS_NCVS_SODA2_URL: str = "https://api.ojp.gov/bjsdataset/v1/gcuy-rt5g.json"
CA_DOJ_HATE_CRIMES_CSV_URL: str = (
    "https://data-openjustice.doj.ca.gov/sites/default/files/dataset/2026-07/Hate%20Crimes_2001-2025.csv"
)
CA_DOJ_PROSECUTION_SURVEY_CSV_URL: str = (
    "https://data-openjustice.doj.ca.gov/sites/default/files/dataset/2026-07/"
    "Hate%20Crime%20Prosecution%20Survey%202004-2025.csv"
)
LAPD_NIBRS_SODA_URL: str = "https://data.lacity.org/resource/k7nn-b2ep.json"
DC_MPD_BIAS_CRIMES_ARCGIS_URL: str = (
    "https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/"
    "Public_Safety_WebMercator/MapServer/7/query"
)
OSF_SUNDOWN_TOWNS_CSV_URL: str = "https://osf.io/download/dhvz8/"

# 50 U.S. States + District of Columbia metadata:
# (state_fips, state_abbr, state_name, census_region_code, census_region_name, lat, lon)
US_51_STATE_METADATA: tuple[tuple[str, str, str, str, str, float, float], ...] = (
    ("01", "AL", "Alabama", "R3_SOUTH", "South", 32.8067, -86.7911),
    ("02", "AK", "Alaska", "R4_WEST", "West", 64.2008, -149.4937),
    ("04", "AZ", "Arizona", "R4_WEST", "West", 34.0489, -111.0937),
    ("05", "AR", "Arkansas", "R3_SOUTH", "South", 34.7465, -92.2896),
    ("06", "CA", "California", "R4_WEST", "West", 36.7783, -119.4179),
    ("08", "CO", "Colorado", "R4_WEST", "West", 39.5501, -105.7821),
    ("09", "CT", "Connecticut", "R1_NORTHEAST", "Northeast", 41.6032, -73.0877),
    ("10", "DE", "Delaware", "R3_SOUTH", "South", 38.9108, -75.5277),
    ("11", "DC", "District of Columbia", "R3_SOUTH", "South", 38.9072, -77.0369),
    ("12", "FL", "Florida", "R3_SOUTH", "South", 27.9944, -81.7603),
    ("13", "GA", "Georgia", "R3_SOUTH", "South", 32.1656, -82.9001),
    ("15", "HI", "Hawaii", "R4_WEST", "West", 21.3069, -157.8583),
    ("16", "ID", "Idaho", "R4_WEST", "West", 44.0682, -114.7420),
    ("17", "IL", "Illinois", "R2_MIDWEST", "Midwest", 40.6331, -89.3985),
    ("18", "IN", "Indiana", "R2_MIDWEST", "Midwest", 40.2672, -86.1349),
    ("19", "IA", "Iowa", "R2_MIDWEST", "Midwest", 41.8780, -93.0977),
    ("20", "KS", "Kansas", "R2_MIDWEST", "Midwest", 39.0119, -98.4842),
    ("21", "KY", "Kentucky", "R3_SOUTH", "South", 37.8393, -84.2700),
    ("22", "LA", "Louisiana", "R3_SOUTH", "South", 30.9843, -91.9623),
    ("23", "ME", "Maine", "R1_NORTHEAST", "Northeast", 45.2538, -69.4455),
    ("24", "MD", "Maryland", "R3_SOUTH", "South", 39.0458, -76.6413),
    ("25", "MA", "Massachusetts", "R1_NORTHEAST", "Northeast", 42.4072, -71.3824),
    ("26", "MI", "Michigan", "R2_MIDWEST", "Midwest", 44.3148, -85.6024),
    ("27", "MN", "Minnesota", "R2_MIDWEST", "Midwest", 46.7296, -94.6859),
    ("28", "MS", "Mississippi", "R3_SOUTH", "South", 32.3547, -89.3985),
    ("29", "MO", "Missouri", "R2_MIDWEST", "Midwest", 37.9643, -91.8318),
    ("30", "MT", "Montana", "R4_WEST", "West", 46.8797, -110.3626),
    ("31", "NE", "Nebraska", "R2_MIDWEST", "Midwest", 41.4925, -99.9018),
    ("32", "NV", "Nevada", "R4_WEST", "West", 38.8026, -116.4194),
    ("33", "NH", "New Hampshire", "R1_NORTHEAST", "Northeast", 43.1939, -71.5724),
    ("34", "NJ", "New Jersey", "R1_NORTHEAST", "Northeast", 40.0583, -74.4057),
    ("35", "NM", "New Mexico", "R4_WEST", "West", 34.5199, -105.8701),
    ("36", "NY", "New York", "R1_NORTHEAST", "Northeast", 42.9538, -75.5268),
    ("37", "NC", "North Carolina", "R3_SOUTH", "South", 35.7596, -79.0193),
    ("38", "ND", "North Dakota", "R2_MIDWEST", "Midwest", 47.5515, -101.0020),
    ("39", "OH", "Ohio", "R2_MIDWEST", "Midwest", 40.4173, -82.9071),
    ("40", "OK", "Oklahoma", "R3_SOUTH", "South", 35.0078, -97.0929),
    ("41", "OR", "Oregon", "R4_WEST", "West", 43.8041, -120.5542),
    ("42", "PA", "Pennsylvania", "R1_NORTHEAST", "Northeast", 41.2033, -77.1945),
    ("44", "RI", "Rhode Island", "R1_NORTHEAST", "Northeast", 41.5801, -71.4774),
    ("45", "SC", "South Carolina", "R3_SOUTH", "South", 33.8361, -81.1637),
    ("46", "SD", "South Dakota", "R2_MIDWEST", "Midwest", 43.9695, -99.9018),
    ("47", "TN", "Tennessee", "R3_SOUTH", "South", 35.5175, -86.5804),
    ("48", "TX", "Texas", "R3_SOUTH", "South", 31.9686, -99.9018),
    ("49", "UT", "Utah", "R4_WEST", "West", 39.3210, -111.0937),
    ("50", "VT", "Vermont", "R1_NORTHEAST", "Northeast", 44.5588, -72.5778),
    ("51", "VA", "Virginia", "R3_SOUTH", "South", 37.4316, -78.6569),
    ("53", "WA", "Washington", "R4_WEST", "West", 47.7511, -120.7401),
    ("54", "WV", "West Virginia", "R3_SOUTH", "South", 38.5976, -80.4549),
    ("55", "WI", "Wisconsin", "R2_MIDWEST", "Midwest", 43.7844, -88.7879),
    ("56", "WY", "Wyoming", "R4_WEST", "West", 43.0760, -107.2903),
)

# Primary-Source Verified State Statutory Hate-Crime Reporting & Classification Modernization
# Registry (2019-2023 staggered adoption cohorts evaluated against never-treated comparison states).
# Every entry cites official state session law, statutory code section, effective date, and .gov URL.
STATE_HATE_CRIME_REPORTING_STATUTES_REGISTRY: dict[str, dict[str, Any]] = {
    "NJ": {
        "first_treat": 2019,
        "effective_date": "2019-04-05",
        "statute_citation": "N.J.S.A. 52:17B-5.3; NJ AG Revised Bias Incident Investigation Standards (Apr. 5, 2019)",
        "policy_mechanism": "Mandatory statewide immediate LEA bias-incident reporting & NJSP Uniform Crime Supplementary Bias Report audit",
        "source_url": "https://www.nj.gov/oag/dcj/agguide/Bias-Invest-Standards_040519.pdf",
    },
    "OR": {
        "first_treat": 2019,
        "effective_date": "2019-07-15",
        "statute_citation": "Or. Laws 2019, ch. 553 (SB 577); ORS 147.380, ORS 181A.225",
        "policy_mechanism": "Renamed Bias Crime, created multilingual Oregon DOJ Bias Response Hotline & mandatory CJC annual data reporting",
        "source_url": "https://olis.oregonlegislature.gov/liz/2019R1/Downloads/MeasureDocument/SB577/B-Engrossed",
    },
    "UT": {
        "first_treat": 2019,
        "effective_date": "2019-05-14",
        "statute_citation": "2019 Utah Laws ch. 504 (SB 103); Utah Code Ann. § 76-3-203.14",
        "policy_mechanism": "Victim Targeting Penalty Enhancement statute & statewide DPS bias-crime reporting classification",
        "source_url": "https://le.utah.gov/~2019/bills/static/sb0103.html",
    },
    "WA": {
        "first_treat": 2019,
        "effective_date": "2019-07-28",
        "statute_citation": "Wash. Laws 2019, ch. 271 (HB 1732); RCW 9A.36.080, RCW 36.28A.030",
        "policy_mechanism": "Modernized Hate Crime Offense statute, mandated WASPC central bias-crime repository & AG working group",
        "source_url": "https://lawfilesext.leg.wa.gov/biennium/2019-20/Pdf/Bills/House%20Bills/1732.pdf",
    },
    "GA": {
        "first_treat": 2020,
        "effective_date": "2020-07-01",
        "statute_citation": "Ga. L. 2020, Act 329 (HB 426); O.C.G.A. §§ 17-10-17, 17-4-20.2",
        "policy_mechanism": "Enacted Georgia hate-crime statute & mandatory GBI bias-crime reporting including explicit zero-reports",
        "source_url": "https://www.legis.ga.gov/api/document/docs/default-source/general-statutes/summary-of-2020-general-statutes.pdf",
    },
    "MD": {
        "first_treat": 2020,
        "effective_date": "2020-10-01",
        "statute_citation": "2020 Md. Laws ch. 367/368 (HB 917 / SB 606, Lt. Richard Collins III Law); Md. Code, Crim. Law § 10-304",
        "policy_mechanism": "Lowered statutory threshold to 'motivated in whole or in substantial part' alongside Pub. Safety § 2-307 reporting",
        "source_url": "https://mgaleg.maryland.gov/2020RS/Chapters_noln/CH_368_sb0606t.pdf",
    },
    "VA": {
        "first_treat": 2020,
        "effective_date": "2020-07-01",
        "statute_citation": "2020 Va. Acts cc. 124, 746, 1171 (HB 276 / HB 618 / SB 179); Va. Code Ann. § 52-8.5",
        "policy_mechanism": "Expanded statutory protected classes & mandatory Virginia State Police central repository hate-crime reporting",
        "source_url": "https://lis.virginia.gov/bill-details/20201/HB276/text/CHAP0124",
    },
    "CO": {
        "first_treat": 2021,
        "effective_date": "2021-06-28",
        "statute_citation": "2021 Colo. Sess. Laws ch. 372 (SB 21-280); C.R.S. § 18-9-121",
        "policy_mechanism": "Lowered bias-motivation threshold to 'in part' & added bias-motivated harassment to Victim Rights Act",
        "source_url": "https://leg.colorado.gov/bills/sb21-280",
    },
    "CA": {
        "first_treat": 2023,
        "effective_date": "2023-01-01",
        "statute_citation": "2022 Cal. Stat. ch. 852 (AB 485); Cal. Penal Code § 13023",
        "policy_mechanism": "Mandated monthly public LEA hate-crime web posting, CA DOJ OpenJustice reporting & AG policy audits",
        "source_url": "https://oag.ca.gov/system/files/media/24-14-cjis.pdf",
    },
    "MN": {
        "first_treat": 2023,
        "effective_date": "2023-08-01",
        "statute_citation": "2023 Minn. Laws ch. 52, art. 4 (HF 181); Minn. Stat. §§ 626.5531, 626.8451, 609.2233",
        "policy_mechanism": "Expanded mandatory peace-officer bias-crime reporting to BCA & recurring POST anti-bias training",
        "source_url": "https://www.revisor.mn.gov/statutes/cite/626.5531",
    },
    "TX": {
        "first_treat": 2023,
        "effective_date": "2023-09-01",
        "statute_citation": "2023 Tex. Gen. Laws (HB 4879); Tex. Gov't Code § 411.042",
        "policy_mechanism": "Mandated statewide Texas NIBRS & monthly hate-crime reporting across all Texas law-enforcement agencies",
        "source_url": "https://txucr.nibrs.com/",
    },
}

# Official Bureau of Justice Statistics (BJS) Special Report NCJ 300954 (Sept. 2021),
# "Hate Crime Victimization, 2005-2019", Table 1 & Appendix Table 5 (2-year rolling averages):
# year -> (total_hate_victimizations, total_hate_se, violent_hate_victimizations, violent_hate_se, violent_rate_per_1k)
BJS_NCJ300954_HATE_CRIME_TABLE_2005_2019: dict[int, tuple[int, int, int, int, float]] = {
    2005: (223_060, 43_684, 198_400, 40_606, 0.8),
    2006: (230_490, 41_304, 211_730, 39_155, 0.9),
    2007: (263_440, 41_808, 236_860, 38_905, 1.0),
    2008: (266_640, 47_841, 241_800, 44_861, 1.0),
    2009: (284_620, 61_025, 267_170, 58_627, 1.1),
    2010: (273_100, 54_876, 255_810, 52_530, 1.0),
    2011: (218_010, 42_840, 195_880, 39_880, 0.8),
    2012: (293_790, 48_156, 263_540, 44_941, 1.0),
    2013: (272_420, 52_884, 242_190, 48_992, 0.9),
    2014: (215_010, 40_019, 194_310, 37_437, 0.7),
    2015: (207_880, 41_455, 192_020, 39_429, 0.7),
    2016: (173_600, 36_079, 155_740, 33_728, 0.6),
    2017: (215_150, 36_274, 194_890, 34_122, 0.7),
    2018: (260_910, 35_866, 241_740, 34_167, 0.9),
    2019: (305_390, 47_019, 268_910, 43_310, 1.0),
}

# Alphabetical California 58-county DOJ code ("01".."58") -> (5-digit FIPS, County Name)
_CA_58_COUNTY_NAMES: tuple[str, ...] = (
    "Alameda", "Alpine", "Amador", "Butte", "Calaveras", "Colusa", "Contra Costa", "Del Norte",
    "El Dorado", "Fresno", "Glenn", "Humboldt", "Imperial", "Inyo", "Kern", "Kings", "Lake",
    "Lassen", "Los Angeles", "Madera", "Marin", "Mariposa", "Mendocino", "Merced", "Modoc",
    "Mono", "Monterey", "Napa", "Nevada", "Orange", "Placer", "Plumas", "Riverside",
    "Sacramento", "San Benito", "San Bernardino", "San Diego", "San Francisco", "San Joaquin",
    "San Luis Obispo", "San Mateo", "Santa Barbara", "Santa Clara", "Santa Cruz", "Shasta",
    "Sierra", "Siskiyou", "Solano", "Sonoma", "Stanislaus", "Sutter", "Tehama", "Trinity",
    "Tulare", "Tuolumne", "Ventura", "Yolo", "Yuba",
)
CA_DOJ_CODE_TO_FIPS_NAME: dict[str, tuple[str, str]] = {
    f"{idx:02d}": (f"06{2 * idx - 1:03d}", name)
    for idx, name in enumerate(_CA_58_COUNTY_NAMES, start=1)
}
CA_COUNTY_NAME_LOWER_TO_FIPS: dict[str, str] = {
    name.lower(): fips for fips, name in CA_DOJ_CODE_TO_FIPS_NAME.values()
}

_NCVS_REGION_CODE_MAP: dict[str, tuple[str, str]] = {
    "1": ("R1_NORTHEAST", "Northeast"),
    "2": ("R2_MIDWEST", "Midwest"),
    "3": ("R3_SOUTH", "South"),
    "4": ("R4_WEST", "West"),
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def _get_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    retries: int = 4,
    base_delay_seconds: float = 0.6,
    use_backoff: bool = True,
) -> tuple[httpx.Response, str]:
    """Execute `_execute_governed_get` with bounded exponential backoff on transient network/5xx errors."""
    last_exc: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            resp, req_uri = _execute_governed_get(client, url, params=params)
            if resp.status_code in _RETRYABLE_STATUS_CODES and attempt + 1 < retries:
                if use_backoff:
                    time.sleep(base_delay_seconds * (2**attempt))
                continue
            return resp, req_uri
        except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError, httpx.ConnectTimeout) as exc:
            last_exc = exc
            if attempt + 1 >= retries:
                raise
            if use_backoff:
                time.sleep(base_delay_seconds * (2**attempt))
    assert last_exc is not None
    raise last_exc


def _macro_bias_category(raw_bias: str | None) -> str:
    text = (raw_bias or "").strip().lower()
    if not text:
        return "ANTI_OTHER_OR_MULTI_BIAS"
    if "jewish" in text or "antisemit" in text:
        return "ANTI_JEWISH"
    if "black" in text or "african american" in text:
        return "ANTI_BLACK"
    if "asian" in text or "pacific islander" in text or "native hawaiian" in text:
        return "ANTI_ASIAN"
    if "hispanic" in text or "latino" in text:
        return "ANTI_HISPANIC_LATINO"
    if any(k in text for k in ("islamic", "muslim", "arab", "sikh", "hindu")):
        return "ANTI_ISLAMIC_ARAB_SIKH"
    if any(k in text for k in ("gay", "lesbian", "bisexual", "transgender", "lgbt", "sexual orientation", "gender non")):
        return "ANTI_LGBTQ"
    if "white" in text:
        return "ANTI_WHITE"
    return "ANTI_OTHER_OR_MULTI_BIAS"


# ---------------------------------------------------------------------------
# 1. FBI Crime Data Explorer (CDE) 50-State + D.C. + National Harvester
# ---------------------------------------------------------------------------


def _parse_fbi_cde_series_payload(
    payload: Mapping[str, Any],
    *,
    entity_label: str,
    start_year: int,
    end_year: int,
    state_fips: str,
    state_abbr: str,
    census_region_code: str,
    census_region_name: str,
    latitude: float,
    longitude: float,
) -> list[dict[str, Any]]:
    actuals = payload.get("actuals")
    pops = payload.get("populations")
    tooltips = payload.get("tooltips")
    if not isinstance(actuals, Mapping) or not isinstance(pops, Mapping):
        raise ArchivalUpstreamError(
            f"Unexpected FBI CDE JSON payload for {entity_label}: missing `actuals` or `populations`."
        )

    inc_series = actuals.get(f"{entity_label} Incidents")
    off_series = actuals.get(f"{entity_label} Offenses")
    if not isinstance(inc_series, Mapping):
        # Fallback: locate first key ending with "Incidents"
        for k, v in actuals.items():
            if str(k).endswith("Incidents") and isinstance(v, Mapping):
                inc_series = v
                break
    if not isinstance(off_series, Mapping):
        for k, v in actuals.items():
            if str(k).endswith("Offenses") and isinstance(v, Mapping):
                off_series = v
                break
    if not isinstance(inc_series, Mapping):
        raise ArchivalUpstreamError(f"FBI CDE payload for {entity_label} missing Incidents series.")

    pop_map = pops.get("population", {}).get(entity_label, {}) if isinstance(pops.get("population"), Mapping) else {}
    ppop_map = (
        pops.get("participated_population", {}).get(entity_label, {})
        if isinstance(pops.get("participated_population"), Mapping)
        else {}
    )
    cov_map = (
        tooltips.get("Percent of Population Coverage", {}).get(entity_label, {})
        if isinstance(tooltips, Mapping) and isinstance(tooltips.get("Percent of Population Coverage"), Mapping)
        else {}
    )

    out_rows: list[dict[str, Any]] = []
    for yr in range(start_year, end_year + 1):
        months = [f"{m:02d}-{yr}" for m in range(1, 13)]
        inc_vals = [float(inc_series[m]) for m in months if inc_series.get(m) is not None]
        off_vals = (
            [float(off_series[m]) for m in months if off_series.get(m) is not None]
            if isinstance(off_series, Mapping)
            else []
        )
        pop_vals = [float(pop_map[m]) for m in months if pop_map.get(m) is not None and float(pop_map[m]) > 0]
        ppop_vals = [float(ppop_map[m]) for m in months if ppop_map.get(m) is not None and float(ppop_map[m]) >= 0]
        cov_vals = [float(cov_map[m]) for m in months if cov_map.get(m) is not None]

        if not pop_vals:
            continue

        incident_count = int(round(sum(inc_vals)))
        offense_count = int(round(sum(off_vals))) if off_vals else incident_count
        population = round(sum(pop_vals) / len(pop_vals), 1)
        participated_pop = round(sum(ppop_vals) / len(ppop_vals), 1) if ppop_vals else 0.0
        if cov_vals:
            cov_pct = sum(cov_vals) / len(cov_vals)
        elif population > 0:
            cov_pct = (participated_pop / population) * 100.0
        else:
            cov_pct = 0.0
        cov_pct = max(0.0, min(100.0, round(cov_pct, 4)))
        cov_share = round(cov_pct / 100.0, 6)

        reported_rate_100k = round((incident_count / population) * 100_000.0, 4) if population > 0 else 0.0
        covered_rate_100k = (
            round((incident_count / participated_pop) * 100_000.0, 4) if participated_pop > 0 else 0.0
        )

        out_rows.append(
            {
                "state_fips": state_fips,
                "state_abbr": state_abbr,
                "state_name": entity_label,
                "census_region_code": census_region_code,
                "census_region_name": census_region_name,
                "year": yr,
                "latitude": latitude,
                "longitude": longitude,
                "incident_count": incident_count,
                "offense_count": offense_count,
                "population": population,
                "participated_population": participated_pop,
                "population_coverage_share": cov_share,
                "agency_coverage_pct": cov_pct,
                "months_reported": len(inc_vals),
                "reported_rate_per_100k": reported_rate_100k,
                "covered_rate_per_100k": covered_rate_100k,
            }
        )
    return out_rows


def harvest_fbi_cde_hate_crime_longitudinal(
    *,
    states: Sequence[tuple[str, str, str, str, str, float, float]] = US_51_STATE_METADATA,
    start_year: int = 1991,
    end_year: int = 2025,
    include_national: bool = True,
    timeout_seconds: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest official keyless FBI Crime Data Explorer (CDE) hate-crime longitudinal panels
    across all 50 states + D.C. and United States national totals (`1991-2025`).

    Returns `(national_rows, state_rows, harvest_receipts)`.
    """
    settings = get_settings()
    national_rows: list[dict[str, Any]] = []
    state_rows: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    params = {
        "type": "counts",
        "from": f"01-{start_year:04d}",
        "to": f"12-{end_year:04d}",
    }

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
    ) as client:
        if include_national:
            nat_url = f"{FBI_CDE_HATE_CRIME_BASE_URL}/national"
            resp, req_uri = _get_with_retry(
                client,
                nat_url,
                params=params,
                use_backoff=(transport is None),
            )
            resp.raise_for_status()
            payload = resp.json()
            national_rows = _parse_fbi_cde_series_payload(
                payload,
                entity_label="United States",
                start_year=start_year,
                end_year=end_year,
                state_fips="00",
                state_abbr="US",
                census_region_code="US_NATIONAL",
                census_region_name="United States",
                latitude=39.8283,
                longitude=-98.5795,
            )
            receipts.append(
                HarvestReceipt(
                    source_system="fbi_cde_hate_crime_api",
                    request_uri=req_uri,
                    fetched_at_iso=_utc_now_iso(),
                    http_status=resp.status_code,
                    response_sha256=_sha256_bytes(resp.content),
                    record_count=len(national_rows),
                )
            )

        for idx_st, (fips, abbr, name, reg_code, reg_name, lat, lon) in enumerate(states):
            if transport is None and idx_st > 0:
                time.sleep(0.12)
            st_url = f"{FBI_CDE_HATE_CRIME_BASE_URL}/state/{abbr}"
            resp, req_uri = _get_with_retry(
                client,
                st_url,
                params=params,
                use_backoff=(transport is None),
            )
            resp.raise_for_status()
            payload = resp.json()
            parsed = _parse_fbi_cde_series_payload(
                payload,
                entity_label=name,
                start_year=start_year,
                end_year=end_year,
                state_fips=fips,
                state_abbr=abbr,
                census_region_code=reg_code,
                census_region_name=reg_name,
                latitude=lat,
                longitude=lon,
            )
            state_rows.extend(parsed)
            receipts.append(
                HarvestReceipt(
                    source_system="fbi_cde_hate_crime_api",
                    request_uri=req_uri,
                    fetched_at_iso=_utc_now_iso(),
                    http_status=resp.status_code,
                    response_sha256=_sha256_bytes(resp.content),
                    record_count=len(parsed),
                )
            )

    national_rows.sort(key=lambda r: int(r["year"]))
    state_rows.sort(key=lambda r: (str(r["state_fips"]), int(r["year"])))
    return national_rows, state_rows, receipts


# ---------------------------------------------------------------------------
# 2. BJS NCVS SODA2 Annual & Regional Complex-Survey Harvester (1995-2024)
# ---------------------------------------------------------------------------


def harvest_bjs_ncvs_annual_complex_survey_panel(
    *,
    years: Sequence[int] = tuple(range(1995, 2025)),
    page_limit: int = 25_000,
    timeout_seconds: float = 45.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest live BJS NCVS Personal Victimization SODA2 microdata (`gcuy-rt5g.json`)
    year by year, validate every row's `notify` indicator and survey weights, and compute
    exact Taylor-linearized stratified-PSU complex survey totals, police non-reporting
    fractions, standard errors, and 95% CIs nationally and by U.S. Census Region.

    Returns `(national_annual_rows, regional_annual_rows, harvest_receipts)`.
    """
    settings = get_settings()
    national_rows: list[dict[str, Any]] = []
    regional_rows: list[dict[str, Any]] = []
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
    ) as client:
        for yr in sorted(set(years)):
            yr_raw_rows: list[dict[str, Any]] = []
            offset = 0
            combined_hasher = hashlib.sha256()
            last_status = 200
            first_uri = ""

            while True:
                params = {
                    "year": str(yr),
                    "$limit": str(page_limit),
                    "$offset": str(offset),
                }
                resp, req_uri = _get_with_retry(
                    client,
                    BJS_NCVS_SODA2_URL,
                    params=params,
                    use_backoff=(transport is None),
                )
                if not first_uri:
                    first_uri = req_uri
                last_status = resp.status_code
                resp.raise_for_status()
                combined_hasher.update(resp.content)
                batch = resp.json()
                if not isinstance(batch, list):
                    raise ArchivalUpstreamError(
                        f"BJS NCVS SODA2 year={yr} returned non-array payload."
                    )
                for raw_item in batch:
                    if isinstance(raw_item, dict):
                        yr_raw_rows.append(raw_item)
                if len(batch) < page_limit:
                    break
                offset += page_limit

            normalized: list[dict[str, Any]] = []
            for idx, raw_item in enumerate(yr_raw_rows):
                try:
                    normalized.append(validate_and_normalize_ncvs_row(raw_item, index=idx))
                except ValueError:
                    continue

            if not normalized:
                continue

            nat_est = compute_ncvs_complex_survey_estimates(normalized, weight_col="wgtviccy")
            national_rows.append(
                {
                    "year": yr,
                    "ncvs_sample_records": nat_est["row_count"],
                    "ncvs_personal_violent_victimizations": nat_est["total_weighted_victimizations"],
                    "ncvs_personal_violent_se": nat_est["total_weighted_se"],
                    "ncvs_personal_violent_ci95_lower": nat_est["total_weighted_ci95_lower"],
                    "ncvs_personal_violent_ci95_upper": nat_est["total_weighted_ci95_upper"],
                    "ncvs_police_nonreporting_share": nat_est["unreported_weighted_fraction"],
                    "ncvs_nonreporting_se": nat_est["unreported_se"],
                    "ncvs_nonreporting_ci95_lower": nat_est["unreported_ci95_lower"],
                    "ncvs_nonreporting_ci95_upper": nat_est["unreported_ci95_upper"],
                    "ncvs_reported_to_police_share": nat_est["reported_weighted_fraction"],
                    "ncvs_strata_count": nat_est["strata_count"],
                    "ncvs_psu_count": nat_est["psu_count"],
                    "ncvs_single_psu_strata_count": nat_est["single_psu_strata_count"],
                }
            )

            # Regional disaggregation (1=Northeast, 2=Midwest, 3=South, 4=West)
            by_reg: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in normalized:
                reg_raw = str(row.get("region") or "").strip()
                if reg_raw in _NCVS_REGION_CODE_MAP:
                    by_reg[reg_raw].append(row)
            for reg_num, (reg_code, reg_name) in _NCVS_REGION_CODE_MAP.items():
                reg_subset = by_reg.get(reg_num, [])
                if not reg_subset:
                    continue
                reg_est = compute_ncvs_complex_survey_estimates(reg_subset, weight_col="wgtviccy")
                regional_rows.append(
                    {
                        "year": yr,
                        "census_region_code": reg_code,
                        "census_region_name": reg_name,
                        "ncvs_sample_records": reg_est["row_count"],
                        "ncvs_personal_violent_victimizations": reg_est["total_weighted_victimizations"],
                        "ncvs_personal_violent_se": reg_est["total_weighted_se"],
                        "ncvs_police_nonreporting_share": reg_est["unreported_weighted_fraction"],
                        "ncvs_nonreporting_se": reg_est["unreported_se"],
                        "ncvs_strata_count": reg_est["strata_count"],
                        "ncvs_psu_count": reg_est["psu_count"],
                    }
                )

            receipts.append(
                HarvestReceipt(
                    source_system="bjs_ncvs_soda2_api",
                    request_uri=first_uri,
                    fetched_at_iso=_utc_now_iso(),
                    http_status=last_status,
                    response_sha256=combined_hasher.hexdigest(),
                    record_count=len(normalized),
                )
            )

    national_rows.sort(key=lambda r: int(r["year"]))
    regional_rows.sort(key=lambda r: (int(r["year"]), str(r["census_region_code"])))
    return national_rows, regional_rows, receipts


# ---------------------------------------------------------------------------
# 3. California DOJ OpenJustice Hate Crimes & Prosecution Survey Harvester
# ---------------------------------------------------------------------------


def harvest_ca_doj_openjustice_hate_crimes(
    *,
    county_denominators_by_fips_year: Mapping[tuple[str, int], Mapping[str, Any]] | None = None,
    timeout_seconds: float = 60.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest live California DOJ OpenJustice Hate Crimes (2001-2025) and Hate Crime
    Prosecution Survey (2004-2025) CSVs, stripping all micro-PII (`RecordId`, suspect fields)
    and aggregating into:
      1. 58-county x year zero-PII panel linked to Decennial Census denominators,
      2. 300-month statewide monthly time series (2001-01..2025-12) for Hawkes/PELT,
      3. 58-county x year DA Prosecution Funnel (referred -> hate-crime filed vs. non-bias filed -> convicted).
    """
    settings = get_settings()
    receipts: list[HarvestReceipt] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent},
    ) as client:
        # 1. Hate Crimes 2001-2025
        resp_hc, uri_hc = _get_with_retry(
            client,
            CA_DOJ_HATE_CRIMES_CSV_URL,
            use_backoff=(transport is None),
        )
        resp_hc.raise_for_status()
        hc_text = resp_hc.content.decode("utf-8-sig", errors="replace")
        reader_hc = csv.DictReader(io.StringIO(hc_text))

        county_agg: dict[tuple[str, str, int], dict[str, int]] = defaultdict(
            lambda: {
                "total_incidents": 0,
                "total_victims": 0,
                "violent_incidents": 0,
                "property_incidents": 0,
                "anti_black": 0,
                "anti_jewish": 0,
                "anti_asian": 0,
                "anti_hispanic": 0,
                "anti_lgbtq": 0,
                "anti_islamic_arab_sikh": 0,
                "anti_white": 0,
                "anti_other": 0,
            }
        )
        monthly_agg: dict[tuple[int, int], dict[str, int]] = defaultdict(
            lambda: {
                "total_incidents": 0,
                "total_victims": 0,
                "violent_incidents": 0,
                "anti_asian": 0,
                "anti_black": 0,
                "anti_jewish": 0,
                "anti_hispanic": 0,
                "anti_lgbtq": 0,
            }
        )

        raw_hc_count = 0
        for row in reader_hc:
            raw_hc_count += 1
            yr_str = str(row.get("ClosedYear") or "").strip()
            if not yr_str.isdigit():
                continue
            yr = int(yr_str)
            mo_str = str(row.get("MonthOccurrence") or "").strip()
            mo = int(mo_str) if mo_str.isdigit() and 1 <= int(mo_str) <= 12 else 0

            cty_code_raw = str(row.get("County") or "").strip().zfill(2)
            fips_info = CA_DOJ_CODE_TO_FIPS_NAME.get(cty_code_raw)
            if fips_info is None:
                continue
            fips, cty_name = fips_info

            victims_raw = str(row.get("TotalNumberOfVictims") or "1").strip()
            victims = int(victims_raw) if victims_raw.isdigit() else 1
            ucr_type = str(row.get("MostSeriousUcrType") or "").strip().lower()
            is_violent = "violent" in ucr_type
            is_property = "property" in ucr_type
            macro_bias = _macro_bias_category(row.get("MostSeriousBias"))

            bucket = county_agg[(fips, cty_name, yr)]
            bucket["total_incidents"] += 1
            bucket["total_victims"] += victims
            if is_violent:
                bucket["violent_incidents"] += 1
            elif is_property:
                bucket["property_incidents"] += 1
            if macro_bias == "ANTI_BLACK":
                bucket["anti_black"] += 1
            elif macro_bias == "ANTI_JEWISH":
                bucket["anti_jewish"] += 1
            elif macro_bias == "ANTI_ASIAN":
                bucket["anti_asian"] += 1
            elif macro_bias == "ANTI_HISPANIC_LATINO":
                bucket["anti_hispanic"] += 1
            elif macro_bias == "ANTI_LGBTQ":
                bucket["anti_lgbtq"] += 1
            elif macro_bias == "ANTI_ISLAMIC_ARAB_SIKH":
                bucket["anti_islamic_arab_sikh"] += 1
            elif macro_bias == "ANTI_WHITE":
                bucket["anti_white"] += 1
            else:
                bucket["anti_other"] += 1

            if 1 <= mo <= 12:
                mb = monthly_agg[(yr, mo)]
                mb["total_incidents"] += 1
                mb["total_victims"] += victims
                if is_violent:
                    mb["violent_incidents"] += 1
                if macro_bias == "ANTI_ASIAN":
                    mb["anti_asian"] += 1
                elif macro_bias == "ANTI_BLACK":
                    mb["anti_black"] += 1
                elif macro_bias == "ANTI_JEWISH":
                    mb["anti_jewish"] += 1
                elif macro_bias == "ANTI_HISPANIC_LATINO":
                    mb["anti_hispanic"] += 1
                elif macro_bias == "ANTI_LGBTQ":
                    mb["anti_lgbtq"] += 1

        receipts.append(
            HarvestReceipt(
                source_system="ca_doj_openjustice_hate_crimes",
                request_uri=uri_hc,
                fetched_at_iso=_utc_now_iso(),
                http_status=resp_hc.status_code,
                response_sha256=_sha256_bytes(resp_hc.content),
                record_count=raw_hc_count,
            )
        )

        # Build balanced 58-county x year rows for 2001-2025 (including 0-incident county-years!)
        years_seen = sorted({yr for _, _, yr in county_agg})
        county_rows: list[dict[str, Any]] = []
        for code_key in sorted(CA_DOJ_CODE_TO_FIPS_NAME):
            fips, cty_name = CA_DOJ_CODE_TO_FIPS_NAME[code_key]
            d2010 = (county_denominators_by_fips_year or {}).get((fips, 2010), {})
            d2020 = (county_denominators_by_fips_year or {}).get((fips, 2020), {})
            p2010 = float(d2010.get("total_population") or 0.0)
            p2020 = float(d2020.get("total_population") or 0.0)
            asian2020 = float(d2020.get("asian_alone_pop") or 0.0)
            black2020 = float(d2020.get("black_alone_pop") or 0.0)
            hisp2020 = float(d2020.get("hispanic_or_latino_pop") or 0.0)

            for yr in years_seen:
                counts = county_agg.get((fips, cty_name, yr))
                if yr <= 2010 and p2010 > 0:
                    pop_yr = p2010
                elif 2010 < yr < 2020 and p2010 > 0 and p2020 > 0:
                    pop_yr = round(p2010 + ((yr - 2010) / 10.0) * (p2020 - p2010))
                else:
                    pop_yr = p2020 if p2020 > 0 else p2010
                tot = counts["total_incidents"] if counts else 0
                county_rows.append(
                    {
                        "county_fips": fips,
                        "county_name": cty_name,
                        "state_abbr": "CA",
                        "year": yr,
                        "total_incidents": tot,
                        "total_victims": counts["total_victims"] if counts else 0,
                        "violent_incidents": counts["violent_incidents"] if counts else 0,
                        "property_incidents": counts["property_incidents"] if counts else 0,
                        "anti_black": counts["anti_black"] if counts else 0,
                        "anti_jewish": counts["anti_jewish"] if counts else 0,
                        "anti_asian": counts["anti_asian"] if counts else 0,
                        "anti_hispanic": counts["anti_hispanic"] if counts else 0,
                        "anti_lgbtq": counts["anti_lgbtq"] if counts else 0,
                        "anti_islamic_arab_sikh": counts["anti_islamic_arab_sikh"] if counts else 0,
                        "anti_white": counts["anti_white"] if counts else 0,
                        "anti_other": counts["anti_other"] if counts else 0,
                        "county_total_population": float(pop_yr) if pop_yr > 0 else 1.0,
                        "county_asian_alone_pop_2020": asian2020,
                        "county_black_alone_pop_2020": black2020,
                        "county_hispanic_pop_2020": hisp2020,
                        "rate_per_100k": round((tot / pop_yr) * 100_000.0, 4) if pop_yr > 0 else 0.0,
                    }
                )

        monthly_rows: list[dict[str, Any]] = []
        month_idx = 0
        for yr in years_seen:
            for mo in range(1, 13):
                mb_opt = monthly_agg.get((yr, mo))
                monthly_rows.append(
                    {
                        "month_index": month_idx,
                        "year": yr,
                        "month": mo,
                        "year_month": f"{yr:04d}-{mo:02d}",
                        "total_incidents": mb_opt["total_incidents"] if mb_opt else 0,
                        "total_victims": mb_opt["total_victims"] if mb_opt else 0,
                        "violent_incidents": mb_opt["violent_incidents"] if mb_opt else 0,
                        "anti_asian": mb_opt["anti_asian"] if mb_opt else 0,
                        "anti_black": mb_opt["anti_black"] if mb_opt else 0,
                        "anti_jewish": mb_opt["anti_jewish"] if mb_opt else 0,
                        "anti_hispanic": mb_opt["anti_hispanic"] if mb_opt else 0,
                        "anti_lgbtq": mb_opt["anti_lgbtq"] if mb_opt else 0,
                        "ca_state_population": 39_538_223.0 if yr >= 2020 else 37_253_956.0,
                    }
                )
                month_idx += 1

        # 2. Hate Crime Prosecution Survey 2004-2025
        resp_pr, uri_pr = _get_with_retry(
            client,
            CA_DOJ_PROSECUTION_SURVEY_CSV_URL,
            use_backoff=(transport is None),
        )
        resp_pr.raise_for_status()
        pr_text = resp_pr.content.decode("utf-8-sig", errors="replace")
        reader_pr = csv.DictReader(io.StringIO(pr_text))
        prosecution_rows: list[dict[str, Any]] = []

        def _int_val(raw_v: Any) -> int:
            s = str(raw_v or "").replace(",", "").strip()
            try:
                return max(0, int(float(s)))
            except ValueError:
                return 0

        for row in reader_pr:
            yr_str = str(row.get("Year") or "").strip()
            if not yr_str.isdigit():
                continue
            yr = int(yr_str)
            ag_type = str(row.get("Agency Type") or "").strip()
            ag_name = str(row.get("Agency Name") or "").strip()
            if not ag_name or ag_name.lower() == "total":
                continue
            referred = _int_val(row.get("Total Hate Crime Cases Referred"))
            filed_hc = _int_val(row.get("Total Cases Filed as Hate Crimes"))
            filed_non_bias = _int_val(row.get("Total Cases Filed as Non-Bias Motivated Crimes"))
            dispositions = _int_val(row.get("Total Dispositions"))
            not_convicted = _int_val(row.get("Not Convicted"))
            total_convictions = _int_val(row.get("Total Convictions"))
            hc_convictions = _int_val(row.get("Total Hate Crime Convictions"))
            guilty_pleas = _int_val(row.get("Guilty plea/Nolo contendere"))
            trial_verdicts = _int_val(row.get("Trial Verdict"))
            other_conv = _int_val(row.get("All Other Convictions"))

            fips = CA_COUNTY_NAME_LOWER_TO_FIPS.get(ag_name.lower(), "06000")
            total_filed = filed_hc + filed_non_bias
            prosecution_rows.append(
                {
                    "year": yr,
                    "county_fips": fips,
                    "agency_type": ag_type,
                    "agency_name": ag_name,
                    "cases_referred": referred,
                    "filed_as_hate_crimes": filed_hc,
                    "filed_as_non_bias_crimes": filed_non_bias,
                    "total_dispositions": dispositions,
                    "not_convicted": not_convicted,
                    "total_convictions": total_convictions,
                    "hate_crime_convictions": hc_convictions,
                    "guilty_pleas": guilty_pleas,
                    "trial_verdicts": trial_verdicts,
                    "other_convictions": other_conv,
                    "hate_crime_filing_share_of_referred": (
                        round(filed_hc / referred, 6) if referred > 0 else None
                    ),
                    "non_bias_diversion_share_of_filed": (
                        round(filed_non_bias / total_filed, 6) if total_filed > 0 else None
                    ),
                    "hate_crime_conviction_share_of_dispositions": (
                        round(hc_convictions / dispositions, 6) if dispositions > 0 else None
                    ),
                }
            )

        receipts.append(
            HarvestReceipt(
                source_system="ca_doj_openjustice_prosecution_survey",
                request_uri=uri_pr,
                fetched_at_iso=_utc_now_iso(),
                http_status=resp_pr.status_code,
                response_sha256=_sha256_bytes(resp_pr.content),
                record_count=len(prosecution_rows),
            )
        )

    county_rows.sort(key=lambda r: (str(r["county_fips"]), int(r["year"])))
    monthly_rows.sort(key=lambda r: (int(r["year"]), int(r["month"])))
    prosecution_rows.sort(key=lambda r: (int(r["year"]), str(r["agency_name"])))
    return county_rows, monthly_rows, prosecution_rows, receipts


# ---------------------------------------------------------------------------
# 4. LAPD NIBRS & DC MPD Bias-Crime Zero-PII Municipal Harvesters
# ---------------------------------------------------------------------------


def harvest_lapd_and_dc_mpd_bias_panels(
    *,
    timeout_seconds: float = 45.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], list[HarvestReceipt]]:
    """Harvest zero-PII municipal hate/bias-crime panels from Los Angeles LAPD NIBRS
    (`k7nn-b2ep`, FIPS 06037) and Washington, D.C. MPD (`MapServer/7`, FIPS 11001),
    stripping all case numbers, street addresses, and exact coordinates while preserving
    explicit `reporting_scope_regime` and `is_partial_year_right_truncated` flags.
    """
    settings = get_settings()
    receipts: list[HarvestReceipt] = []
    agg_rows: list[dict[str, Any]] = []

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
    ) as client:
        # 1. LAPD NIBRS Hate Crimes
        resp_la, uri_la = _get_with_retry(
            client,
            LAPD_NIBRS_SODA_URL,
            params={"$where": "hate_crime='Yes'", "$limit": "50000"},
            use_backoff=(transport is None),
        )
        resp_la.raise_for_status()
        la_raw = resp_la.json()
        if not isinstance(la_raw, list):
            raise ArchivalUpstreamError("LAPD NIBRS SODA endpoint returned non-list payload.")

        seen_la_cases: set[str] = set()
        la_buckets: dict[tuple[int, str], dict[str, int]] = defaultdict(
            lambda: {"incident_count": 0, "transit_related_count": 0, "victim_count": 0}
        )
        la_max_date = ""
        for item in la_raw:
            if not isinstance(item, Mapping):
                continue
            case_id = str(item.get("caseno") or item.get("uniquenibrno") or "").strip()
            if case_id and case_id in seen_la_cases:
                continue
            if case_id:
                seen_la_cases.add(case_id)
            date_occ = str(item.get("date_occ") or "").strip()
            if len(date_occ) < 4 or not date_occ[:4].isdigit():
                continue
            yr = int(date_occ[:4])
            if date_occ[:10] > la_max_date:
                la_max_date = date_occ[:10]
            crime_against = str(item.get("crime_against") or "Other").strip().upper()
            b = la_buckets[(yr, crime_against)]
            b["incident_count"] += 1
            if str(item.get("transit_related_crime") or "").strip().lower() in {"yes", "y", "1", "true"}:
                b["transit_related_count"] += 1
            v_str = str(item.get("totalvictimcount") or "1").strip()
            b["victim_count"] += int(v_str) if v_str.isdigit() else 1

        for (yr, cat), b in sorted(la_buckets.items()):
            agg_rows.append(
                {
                    "jurisdiction_slug": "los_angeles_lapd",
                    "jurisdiction_name": "Los Angeles Police Department (LAPD NIBRS)",
                    "state_abbr": "CA",
                    "county_fips": "06037",
                    "year": yr,
                    "category_label": f"CRIME_AGAINST_{cat}",
                    "incident_count": b["incident_count"],
                    "victim_count": b["victim_count"],
                    "transit_related_count": b["transit_related_count"],
                    "county_total_population_2020": 10_014_009.0,
                    "reporting_scope_regime": "LAPD_NIBRS_CRIMINAL_HATE_CRIMES",
                    "is_partial_year_right_truncated": bool(yr >= 2026),
                    "latest_observed_date": la_max_date,
                }
            )
        receipts.append(
            HarvestReceipt(
                source_system="los_angeles_lapd_nibrs_open_data",
                request_uri=uri_la,
                fetched_at_iso=_utc_now_iso(),
                http_status=resp_la.status_code,
                response_sha256=_sha256_bytes(resp_la.content),
                record_count=len(la_raw),
            )
        )

        # 2. DC MPD Bias-Related Crimes (paginated ArcGIS REST)
        dc_features: list[dict[str, Any]] = []
        dc_hasher = hashlib.sha256()
        dc_offset = 0
        dc_first_uri = ""
        dc_status = 200
        while True:
            resp_dc, uri_dc = _get_with_retry(
                client,
                DC_MPD_BIAS_CRIMES_ARCGIS_URL,
                params={
                    "where": "1=1",
                    "outFields": "CCN,REPORT_YEAR,MONTH,TYPE_OF_HATE_BIAS,TARGETED_GROUP,TOP_OFFENSE_TYPE",
                    "returnGeometry": "false",
                    "resultRecordCount": "2000",
                    "resultOffset": str(dc_offset),
                    "f": "json",
                },
                use_backoff=(transport is None),
            )
            if not dc_first_uri:
                dc_first_uri = uri_dc
            dc_status = resp_dc.status_code
            resp_dc.raise_for_status()
            dc_hasher.update(resp_dc.content)
            payload_dc = resp_dc.json()
            feats = payload_dc.get("features") if isinstance(payload_dc, Mapping) else None
            if not isinstance(feats, list) or not feats:
                break
            dc_features.extend(feats)
            if not payload_dc.get("exceededTransferLimit", False) and len(feats) < 2000:
                break
            dc_offset += len(feats)

        seen_dc_ccn: set[str] = set()
        dc_buckets: dict[tuple[int, str], int] = defaultdict(int)
        for feat in dc_features:
            attrs = feat.get("attributes") if isinstance(feat, Mapping) else None
            if not isinstance(attrs, Mapping):
                continue
            ccn = str(attrs.get("CCN") or "").strip()
            yr_str = str(attrs.get("REPORT_YEAR") or "").strip()
            if not yr_str.isdigit():
                continue
            yr = int(yr_str)
            dedup_key = f"{yr}:{ccn}" if ccn else ""
            if dedup_key and dedup_key in seen_dc_ccn:
                continue
            if dedup_key:
                seen_dc_ccn.add(dedup_key)
            bias_txt = " ".join(
                str(attrs.get(k) or "") for k in ("TYPE_OF_HATE_BIAS", "TARGETED_GROUP")
            )
            macro = _macro_bias_category(bias_txt)
            dc_buckets[(yr, macro)] += 1

        for (yr, macro), cnt in sorted(dc_buckets.items()):
            agg_rows.append(
                {
                    "jurisdiction_slug": "washington_dc_mpd",
                    "jurisdiction_name": "Washington, D.C. Metropolitan Police Department (D.C. Code § 22-3700)",
                    "state_abbr": "DC",
                    "county_fips": "11001",
                    "year": yr,
                    "category_label": macro,
                    "incident_count": cnt,
                    "victim_count": cnt,
                    "transit_related_count": 0,
                    "county_total_population_2020": 689_545.0,
                    "reporting_scope_regime": "DC_MPD_STATUTORY_BIAS_CRIMES_22_3700",
                    "is_partial_year_right_truncated": bool(yr >= 2026),
                    "latest_observed_date": f"{yr:04d}",
                }
            )
        receipts.append(
            HarvestReceipt(
                source_system="washington_dc_mpd_bias_open_data",
                request_uri=dc_first_uri,
                fetched_at_iso=_utc_now_iso(),
                http_status=dc_status,
                response_sha256=dc_hasher.hexdigest(),
                record_count=len(dc_features),
            )
        )

    agg_rows.sort(key=lambda r: (str(r["jurisdiction_slug"]), int(r["year"]), str(r["category_label"])))
    return agg_rows, receipts


# ---------------------------------------------------------------------------
# 5. OSF 2025 Historical U.S. Sundown Towns Census Linkage Harvester (CC0 1.0)
# ---------------------------------------------------------------------------


def harvest_osf_historical_sundown_towns(
    *,
    timeout_seconds: float = 45.0,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[dict[str, Any]], HarvestReceipt]:
    """Harvest the CC0 1.0 2025 OSF Historical U.S. Sundown Towns Census Linkage
    (`osf.io/fh7r6`, direct file `osf.io/download/dhvz8/`), parsing embedded newlines via
    `csv.DictReader` and stripping raw narrative `comments` while retaining all structured
    analytical, confidence, ordinance, excluded-group, and 1970-2020 NHGIS/FIPS columns.
    """
    settings = get_settings()
    assert_domain_permitted(OSF_SUNDOWN_TOWNS_CSV_URL)

    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent},
    ) as client:
        resp, req_uri = _get_with_retry(
            client,
            OSF_SUNDOWN_TOWNS_CSV_URL,
            use_backoff=(transport is None),
        )
        resp.raise_for_status()
        text = resp.content.decode("utf-8-sig", errors="replace")

    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict[str, Any]] = []

    def _clean(val: Any) -> str | None:
        s = str(val or "").strip()
        return None if (not s or s.upper() == "NA") else s

    for raw in reader:
        uid = _clean(raw.get("unique_id"))
        state = _clean(raw.get("state"))
        town = _clean(raw.get("town")) or _clean(raw.get("clean_name"))
        if not uid or not state:
            continue
        treated_raw = _clean(raw.get("treated"))
        treated_int = int(treated_raw) if treated_raw and treated_raw.isdigit() else 0
        rows.append(
            {
                "unique_id": uid,
                "entity_type": _clean(raw.get("type")) or "place",
                "state_abbr": state.upper(),
                "town_name": town or "",
                "county_name": _clean(raw.get("county")),
                "county_fips": _clean(raw.get("county_fips")),
                "treated_sundown_indicator": treated_int,
                "confidence_level": _clean(raw.get("confidence_level")),
                "ordinance_recorded": _clean(raw.get("ordinance")),
                "exclusion_method": _clean(raw.get("exclusion_method")),
                "excluded_groups": _clean(raw.get("excluded_groups")),
                "match_assignment_method": _clean(raw.get("match_assignment_method")),
                "contemporary_place_match": _clean(raw.get("contemporary_place_match")),
                "place_nhgis": _clean(raw.get("PLACENHG")),
                "gjoin_1970": _clean(raw.get("GJOIN1970")),
                "gjoin_1980": _clean(raw.get("GJOIN1980")),
                "gjoin_1990": _clean(raw.get("GJOIN1990")),
                "gjoin_2000": _clean(raw.get("GJOIN2000")),
                "gjoin_2010": _clean(raw.get("GJOIN2010")),
                "gjoin_2020": _clean(raw.get("GJOIN2020")),
                "nhgis_code": _clean(raw.get("NHGISCODE")),
                "reference_url": _clean(raw.get("townurl")),
            }
        )

    receipt = HarvestReceipt(
        source_system="osf_historical_sundown_towns_cc0",
        request_uri=req_uri,
        fetched_at_iso=_utc_now_iso(),
        http_status=resp.status_code,
        response_sha256=_sha256_bytes(resp.content),
        record_count=len(rows),
    )
    rows.sort(key=lambda r: (str(r["state_abbr"]), str(r["unique_id"])))
    return rows, receipt
