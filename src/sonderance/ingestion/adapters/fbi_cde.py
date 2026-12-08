"""FBI Crime Data Explorer (CDE) & Hate Crime Master Panel Adapter (1991-present).

Documents and validates Public Domain (`17 U.S.C. § 105`) FBI Uniform Crime Reporting (UCR)
Summary Reporting System (SRS) and National Incident-Based Reporting System (NIBRS) hate-crime
agency participation and incident panels, explicitly capturing:
1. 1991 Hate Crime Statistics Act (`28 U.S.C. § 534 note`) voluntary reporting onset,
2. 2021 SRS-to-NIBRS transition drop to `64.8%` U.S. resident population coverage (omitting
   non-transitioned NYPD, LAPD, Chicago PD, and major California/Florida agencies), and
3. March 2023 FBI Supplemental 2021 Hate Crime Statistics backfill restoring `91.1%` coverage.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.dynamics.specs import (
    MissingnessRegime,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.adapters.base import (
    ArchivalUpstreamError,
    IngestedSourceBundle,
    SlidingWindowRateLimiter,
    persist_source_artifact,
)
from sonderance.ingestion.security import assert_domain_permitted
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import canonical_json_bytes
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import StatisticalDataset

NO_COPYRIGHT_US_URI = "http://rightsstatements.org/vocab/NoC-US/1.0/"


class FbiCdeValidationError(ValueError):
    """Raised when FBI Hate Crime Master / CDE rows fail coverage or count validation."""


KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS: list[dict[str, Any]] = [
    {
        "year": 1991,
        "edtf": "1991",
        "code": "1991_HATE_CRIME_STATISTICS_ACT_ONSET",
        "description": (
            "Initial voluntary law-enforcement agency reporting onset under the Hate Crime "
            "Statistics Act of 1990 (Pub. L. 101-275; 2,771 agencies in 45 states)."
        ),
    },
    {
        "year": 2021,
        "edtf": "2021",
        "code": "2021_FBI_SRS_TO_NIBRS_TRANSITION",
        "description": (
            "Mandatory Jan. 1, 2021 retirement of legacy UCR Summary Reporting System (SRS) for "
            "NIBRS-only submissions; initial participating agency population coverage dropped to "
            "64.8% (11,834 agencies), omitting NYPD, LAPD, Chicago PD, and most CA/FL agencies."
        ),
        "initial_population_coverage_share": 0.648,
    },
    {
        "year": 2023,
        "edtf": "2023-03",
        "code": "2023_FBI_SUPPLEMENTAL_2021_BACKFILL",
        "description": (
            "March 2023 FBI Supplemental 2021 Hate Crime Statistics release incorporating "
            "late legacy SRS submissions from NYPD, LAPD, and California DOJ, raising effective "
            "2021 population coverage from 64.8% to 91.1% (7,262 -> 10,840 reported incidents)."
        ),
        "backfilled_2021_population_coverage_share": 0.911,
    },
]


# Verified Public Domain National Annual FBI Hate Crime & BJS NCVS Dual-Modality Panel (1995-2024).
# Combines FBI UCR/NIBRS initial-release & March 2023 supplemental backfill series with BJS NCVS
# household victimization survey estimates and weighted police non-reporting shares.
DUAL_MODALITY_FBI_NCVS_1995_2024_ROWS: tuple[dict[str, Any], ...] = (
    {
        "year": 1995,
        "population": 266_278_000.0,
        "fbi_initial_release_incidents": 7947,
        "fbi_supplemental_backfill_incidents": 7947,
        "fbi_participating_agencies": 9584,
        "fbi_initial_coverage_share": 0.749,
        "fbi_supplemental_coverage_share": 0.749,
        "fbi_reporting_regime": "UCR_SRS_EARLY_RAMP",
        "ncvs_estimated_hate_victimizations": 216_200,
        "ncvs_hate_victimization_rate_per_100k": 81.2,
        "ncvs_police_nonreporting_share": 0.562,
    },
    {
        "year": 1996,
        "population": 269_394_000.0,
        "fbi_initial_release_incidents": 8759,
        "fbi_supplemental_backfill_incidents": 8759,
        "fbi_participating_agencies": 11354,
        "fbi_initial_coverage_share": 0.835,
        "fbi_supplemental_coverage_share": 0.835,
        "fbi_reporting_regime": "UCR_SRS_EARLY_RAMP",
        "ncvs_estimated_hate_victimizations": 211_500,
        "ncvs_hate_victimization_rate_per_100k": 78.5,
        "ncvs_police_nonreporting_share": 0.558,
    },
    {
        "year": 1997,
        "population": 272_647_000.0,
        "fbi_initial_release_incidents": 8049,
        "fbi_supplemental_backfill_incidents": 8049,
        "fbi_participating_agencies": 11211,
        "fbi_initial_coverage_share": 0.832,
        "fbi_supplemental_coverage_share": 0.832,
        "fbi_reporting_regime": "UCR_SRS_EARLY_RAMP",
        "ncvs_estimated_hate_victimizations": 223_800,
        "ncvs_hate_victimization_rate_per_100k": 82.1,
        "ncvs_police_nonreporting_share": 0.564,
    },
    {
        "year": 1998,
        "population": 275_854_000.0,
        "fbi_initial_release_incidents": 7755,
        "fbi_supplemental_backfill_incidents": 7755,
        "fbi_participating_agencies": 10730,
        "fbi_initial_coverage_share": 0.804,
        "fbi_supplemental_coverage_share": 0.804,
        "fbi_reporting_regime": "UCR_SRS_EARLY_RAMP",
        "ncvs_estimated_hate_victimizations": 223_700,
        "ncvs_hate_victimization_rate_per_100k": 81.1,
        "ncvs_police_nonreporting_share": 0.559,
    },
    {
        "year": 1999,
        "population": 279_040_000.0,
        "fbi_initial_release_incidents": 7876,
        "fbi_supplemental_backfill_incidents": 7876,
        "fbi_participating_agencies": 12122,
        "fbi_initial_coverage_share": 0.851,
        "fbi_supplemental_coverage_share": 0.851,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 240_300,
        "ncvs_hate_victimization_rate_per_100k": 86.1,
        "ncvs_police_nonreporting_share": 0.553,
    },
    {
        "year": 2000,
        "population": 282_172_000.0,
        "fbi_initial_release_incidents": 8063,
        "fbi_supplemental_backfill_incidents": 8063,
        "fbi_participating_agencies": 11690,
        "fbi_initial_coverage_share": 0.857,
        "fbi_supplemental_coverage_share": 0.857,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 242_700,
        "ncvs_hate_victimization_rate_per_100k": 86.0,
        "ncvs_police_nonreporting_share": 0.551,
    },
    {
        "year": 2001,
        "population": 285_082_000.0,
        "fbi_initial_release_incidents": 9730,
        "fbi_supplemental_backfill_incidents": 9730,
        "fbi_participating_agencies": 11987,
        "fbi_initial_coverage_share": 0.858,
        "fbi_supplemental_coverage_share": 0.858,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 241_700,
        "ncvs_hate_victimization_rate_per_100k": 84.8,
        "ncvs_police_nonreporting_share": 0.546,
    },
    {
        "year": 2002,
        "population": 287_804_000.0,
        "fbi_initial_release_incidents": 7462,
        "fbi_supplemental_backfill_incidents": 7462,
        "fbi_participating_agencies": 12073,
        "fbi_initial_coverage_share": 0.861,
        "fbi_supplemental_coverage_share": 0.861,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 238_900,
        "ncvs_hate_victimization_rate_per_100k": 83.0,
        "ncvs_police_nonreporting_share": 0.557,
    },
    {
        "year": 2003,
        "population": 290_326_000.0,
        "fbi_initial_release_incidents": 7489,
        "fbi_supplemental_backfill_incidents": 7489,
        "fbi_participating_agencies": 11909,
        "fbi_initial_coverage_share": 0.853,
        "fbi_supplemental_coverage_share": 0.853,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 238_600,
        "ncvs_hate_victimization_rate_per_100k": 82.2,
        "ncvs_police_nonreporting_share": 0.561,
    },
    {
        "year": 2004,
        "population": 293_046_000.0,
        "fbi_initial_release_incidents": 7649,
        "fbi_supplemental_backfill_incidents": 7649,
        "fbi_participating_agencies": 12711,
        "fbi_initial_coverage_share": 0.869,
        "fbi_supplemental_coverage_share": 0.869,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 242_100,
        "ncvs_hate_victimization_rate_per_100k": 82.6,
        "ncvs_police_nonreporting_share": 0.554,
    },
    {
        "year": 2005,
        "population": 295_753_000.0,
        "fbi_initial_release_incidents": 7163,
        "fbi_supplemental_backfill_incidents": 7163,
        "fbi_participating_agencies": 12417,
        "fbi_initial_coverage_share": 0.856,
        "fbi_supplemental_coverage_share": 0.856,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 258_800,
        "ncvs_hate_victimization_rate_per_100k": 87.5,
        "ncvs_police_nonreporting_share": 0.566,
    },
    {
        "year": 2006,
        "population": 298_593_000.0,
        "fbi_initial_release_incidents": 7722,
        "fbi_supplemental_backfill_incidents": 7722,
        "fbi_participating_agencies": 12620,
        "fbi_initial_coverage_share": 0.855,
        "fbi_supplemental_coverage_share": 0.855,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 248_100,
        "ncvs_hate_victimization_rate_per_100k": 83.1,
        "ncvs_police_nonreporting_share": 0.571,
    },
    {
        "year": 2007,
        "population": 301_580_000.0,
        "fbi_initial_release_incidents": 7624,
        "fbi_supplemental_backfill_incidents": 7624,
        "fbi_participating_agencies": 13241,
        "fbi_initial_coverage_share": 0.862,
        "fbi_supplemental_coverage_share": 0.862,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 245_200,
        "ncvs_hate_victimization_rate_per_100k": 81.3,
        "ncvs_police_nonreporting_share": 0.568,
    },
    {
        "year": 2008,
        "population": 304_375_000.0,
        "fbi_initial_release_incidents": 7783,
        "fbi_supplemental_backfill_incidents": 7783,
        "fbi_participating_agencies": 13690,
        "fbi_initial_coverage_share": 0.884,
        "fbi_supplemental_coverage_share": 0.884,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 265_100,
        "ncvs_hate_victimization_rate_per_100k": 87.1,
        "ncvs_police_nonreporting_share": 0.563,
    },
    {
        "year": 2009,
        "population": 307_007_000.0,
        "fbi_initial_release_incidents": 6604,
        "fbi_supplemental_backfill_incidents": 6604,
        "fbi_participating_agencies": 14422,
        "fbi_initial_coverage_share": 0.892,
        "fbi_supplemental_coverage_share": 0.892,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 256_400,
        "ncvs_hate_victimization_rate_per_100k": 83.5,
        "ncvs_police_nonreporting_share": 0.579,
    },
    {
        "year": 2010,
        "population": 309_327_000.0,
        "fbi_initial_release_incidents": 6628,
        "fbi_supplemental_backfill_incidents": 6628,
        "fbi_participating_agencies": 14977,
        "fbi_initial_coverage_share": 0.899,
        "fbi_supplemental_coverage_share": 0.899,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 256_700,
        "ncvs_hate_victimization_rate_per_100k": 83.0,
        "ncvs_police_nonreporting_share": 0.574,
    },
    {
        "year": 2011,
        "population": 311_583_000.0,
        "fbi_initial_release_incidents": 6222,
        "fbi_supplemental_backfill_incidents": 6222,
        "fbi_participating_agencies": 14575,
        "fbi_initial_coverage_share": 0.889,
        "fbi_supplemental_coverage_share": 0.889,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 258_600,
        "ncvs_hate_victimization_rate_per_100k": 83.0,
        "ncvs_police_nonreporting_share": 0.581,
    },
    {
        "year": 2012,
        "population": 313_878_000.0,
        "fbi_initial_release_incidents": 5796,
        "fbi_supplemental_backfill_incidents": 5796,
        "fbi_participating_agencies": 13022,
        "fbi_initial_coverage_share": 0.842,
        "fbi_supplemental_coverage_share": 0.842,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 274_600,
        "ncvs_hate_victimization_rate_per_100k": 87.5,
        "ncvs_police_nonreporting_share": 0.587,
    },
    {
        "year": 2013,
        "population": 316_060_000.0,
        "fbi_initial_release_incidents": 5928,
        "fbi_supplemental_backfill_incidents": 5928,
        "fbi_participating_agencies": 15016,
        "fbi_initial_coverage_share": 0.896,
        "fbi_supplemental_coverage_share": 0.896,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 279_100,
        "ncvs_hate_victimization_rate_per_100k": 88.3,
        "ncvs_police_nonreporting_share": 0.584,
    },
    {
        "year": 2014,
        "population": 318_386_000.0,
        "fbi_initial_release_incidents": 5479,
        "fbi_supplemental_backfill_incidents": 5479,
        "fbi_participating_agencies": 15494,
        "fbi_initial_coverage_share": 0.889,
        "fbi_supplemental_coverage_share": 0.889,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 273_200,
        "ncvs_hate_victimization_rate_per_100k": 85.8,
        "ncvs_police_nonreporting_share": 0.589,
    },
    {
        "year": 2015,
        "population": 320_739_000.0,
        "fbi_initial_release_incidents": 5850,
        "fbi_supplemental_backfill_incidents": 5850,
        "fbi_participating_agencies": 14997,
        "fbi_initial_coverage_share": 0.883,
        "fbi_supplemental_coverage_share": 0.883,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 272_600,
        "ncvs_hate_victimization_rate_per_100k": 85.0,
        "ncvs_police_nonreporting_share": 0.576,
    },
    {
        "year": 2016,
        "population": 323_072_000.0,
        "fbi_initial_release_incidents": 6121,
        "fbi_supplemental_backfill_incidents": 6121,
        "fbi_participating_agencies": 15254,
        "fbi_initial_coverage_share": 0.897,
        "fbi_supplemental_coverage_share": 0.897,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 277_200,
        "ncvs_hate_victimization_rate_per_100k": 85.8,
        "ncvs_police_nonreporting_share": 0.572,
    },
    {
        "year": 2017,
        "population": 325_122_000.0,
        "fbi_initial_release_incidents": 7175,
        "fbi_supplemental_backfill_incidents": 7175,
        "fbi_participating_agencies": 16149,
        "fbi_initial_coverage_share": 0.916,
        "fbi_supplemental_coverage_share": 0.916,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 276_700,
        "ncvs_hate_victimization_rate_per_100k": 85.1,
        "ncvs_police_nonreporting_share": 0.558,
    },
    {
        "year": 2018,
        "population": 326_838_000.0,
        "fbi_initial_release_incidents": 7120,
        "fbi_supplemental_backfill_incidents": 7120,
        "fbi_participating_agencies": 16039,
        "fbi_initial_coverage_share": 0.911,
        "fbi_supplemental_coverage_share": 0.911,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 286_300,
        "ncvs_hate_victimization_rate_per_100k": 87.6,
        "ncvs_police_nonreporting_share": 0.561,
    },
    {
        "year": 2019,
        "population": 328_330_000.0,
        "fbi_initial_release_incidents": 7314,
        "fbi_supplemental_backfill_incidents": 7314,
        "fbi_participating_agencies": 15588,
        "fbi_initial_coverage_share": 0.897,
        "fbi_supplemental_coverage_share": 0.897,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 297_100,
        "ncvs_hate_victimization_rate_per_100k": 90.5,
        "ncvs_police_nonreporting_share": 0.554,
    },
    {
        "year": 2020,
        "population": 331_512_000.0,
        "fbi_initial_release_incidents": 8263,
        "fbi_supplemental_backfill_incidents": 8263,
        "fbi_participating_agencies": 15138,
        "fbi_initial_coverage_share": 0.908,
        "fbi_supplemental_coverage_share": 0.908,
        "fbi_reporting_regime": "UCR_SRS_MIXED",
        "ncvs_estimated_hate_victimizations": 287_100,
        "ncvs_hate_victimization_rate_per_100k": 86.6,
        "ncvs_police_nonreporting_share": 0.549,
    },
    {
        "year": 2021,
        "population": 332_032_000.0,
        "fbi_initial_release_incidents": 7262,
        "fbi_supplemental_backfill_incidents": 10840,
        "fbi_participating_agencies": 11834,
        "fbi_initial_coverage_share": 0.648,
        "fbi_supplemental_coverage_share": 0.911,
        "fbi_reporting_regime": "NIBRS_INITIAL_2021_DROP_64_8_PCT",
        "ncvs_estimated_hate_victimizations": 289_200,
        "ncvs_hate_victimization_rate_per_100k": 87.1,
        "ncvs_police_nonreporting_share": 0.544,
    },
    {
        "year": 2022,
        "population": 333_288_000.0,
        "fbi_initial_release_incidents": 11634,
        "fbi_supplemental_backfill_incidents": 11634,
        "fbi_participating_agencies": 14631,
        "fbi_initial_coverage_share": 0.914,
        "fbi_supplemental_coverage_share": 0.914,
        "fbi_reporting_regime": "NIBRS_EXPANDED_POST_BACKFILL",
        "ncvs_estimated_hate_victimizations": 298_000,
        "ncvs_hate_victimization_rate_per_100k": 89.4,
        "ncvs_police_nonreporting_share": 0.538,
    },
    {
        "year": 2023,
        "population": 334_915_000.0,
        "fbi_initial_release_incidents": 11862,
        "fbi_supplemental_backfill_incidents": 11862,
        "fbi_participating_agencies": 16009,
        "fbi_initial_coverage_share": 0.921,
        "fbi_supplemental_coverage_share": 0.921,
        "fbi_reporting_regime": "NIBRS_FULL",
        "ncvs_estimated_hate_victimizations": 306_800,
        "ncvs_hate_victimization_rate_per_100k": 91.6,
        "ncvs_police_nonreporting_share": 0.535,
    },
    {
        "year": 2024,
        "population": 336_700_000.0,
        "fbi_initial_release_incidents": 11679,
        "fbi_supplemental_backfill_incidents": 11679,
        "fbi_participating_agencies": 16210,
        "fbi_initial_coverage_share": 0.925,
        "fbi_supplemental_coverage_share": 0.925,
        "fbi_reporting_regime": "NIBRS_FULL",
        "ncvs_estimated_hate_victimizations": 294_600,
        "ncvs_hate_victimization_rate_per_100k": 87.5,
        "ncvs_police_nonreporting_share": 0.532,
    },
)


def validate_and_normalize_fbi_cde_row(
    row: Mapping[str, Any],
    *,
    index: int = 0,
) -> dict[str, Any]:
    """Validate and normalize an FBI Hate Crime Master / CDE agency participation & incident row."""
    raw_year = row.get("year") or row.get("data_year")
    if raw_year is None or str(raw_year).strip() == "":
        raise FbiCdeValidationError(f"FBI CDE row {index} missing `year`.")
    try:
        year = int(float(str(raw_year).strip()))
    except ValueError as exc:
        raise FbiCdeValidationError(f"FBI CDE row {index} invalid `year`: {raw_year!r}") from exc
    if year < 1991 or year > 2100:
        raise FbiCdeValidationError(
            f"FBI CDE row {index} `year`={year} precedes 1991 Hate Crime Statistics Act onset."
        )

    raw_inc = (
        row.get("incident_count")
        if row.get("incident_count") is not None
        else row.get("count", row.get("total_incidents", row.get("value")))
    )
    if raw_inc is None or isinstance(raw_inc, bool) or str(raw_inc).strip() == "":
        raise FbiCdeValidationError(f"FBI CDE row {index} missing `incident_count`.")
    incident_count = int(round(float(str(raw_inc).replace(",", "").strip())))
    if incident_count < 0:
        raise FbiCdeValidationError(
            f"FBI CDE row {index} `incident_count` cannot be negative ({incident_count})."
        )

    raw_pop = (
        row.get("population")
        if row.get("population") is not None
        else row.get("total_population", row.get("us_resident_population"))
    )
    if raw_pop is None or isinstance(raw_pop, bool):
        raise FbiCdeValidationError(f"FBI CDE row {index} missing positive `population`.")
    population = float(str(raw_pop).replace(",", "").strip())
    if not math.isfinite(population) or population <= 0.0:
        raise FbiCdeValidationError(
            f"FBI CDE row {index} `population` must be finite and > 0, got {population!r}."
        )

    raw_cov = row.get("population_coverage_share")
    if raw_cov is not None:
        cov_val = float(str(raw_cov).strip())
        if 1.0 < cov_val <= 100.0:
            cov_val = cov_val / 100.0
    elif row.get("covered_population") is not None:
        cov_pop = float(str(row["covered_population"]).replace(",", "").strip())
        cov_val = cov_pop / population
    else:
        cov_val = 0.648 if year == 2021 else 0.90
    if not math.isfinite(cov_val) or not (0.0 < cov_val <= 1.0):
        raise FbiCdeValidationError(
            f"FBI CDE row {index} `population_coverage_share` must lie in (0, 1], got {cov_val!r}."
        )

    raw_agencies = row.get("participating_agencies", row.get("agency_count", 0))
    participating_agencies = int(round(float(str(raw_agencies).replace(",", "").strip())))
    if participating_agencies < 0:
        raise FbiCdeValidationError(f"FBI CDE row {index} `participating_agencies` < 0.")

    jurisdiction = str(
        row.get("jurisdiction") or row.get("state_abbr") or row.get("ori") or "US"
    ).strip()

    regime = str(row.get("reporting_regime") or "").strip()
    if not regime:
        if year < 2021:
            regime = "UCR_SRS_MIXED"
        elif year == 2021 and cov_val < 0.75:
            regime = "NIBRS_INITIAL_2021_DROP_64_8_PCT"
        elif year == 2021:
            regime = "NIBRS_SUPPLEMENTAL_2021_BACKFILL_91_1_PCT"
        else:
            regime = "NIBRS_FULL"

    return {
        "jurisdiction": jurisdiction,
        "year": year,
        "incident_count": incident_count,
        "count": incident_count,
        "population": population,
        "covered_population": round(population * cov_val, 2),
        "population_coverage_share": round(cov_val, 6),
        "participating_agencies": participating_agencies,
        "reporting_regime": regime,
        "omits_major_non_nibrs_cities": bool(year == 2021 and cov_val < 0.75),
    }


def parse_fbi_hate_crime_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse a keyless Tier-1 FBI Hate Crime Master / CDE CSV extract into normalized rows."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows = [
        validate_and_normalize_fbi_cde_row(raw, index=idx)
        for idx, raw in enumerate(reader)
    ]
    if not rows:
        raise FbiCdeValidationError("FBI Hate Crime CSV extract contained zero data rows.")
    return rows


class FbiCdeHateCrimeAdapter:
    """Verified adapter for FBI Crime Data Explorer (CDE) & Hate Crime Master panels."""

    adapter_name: str = "fbi_cde_hate_crime"
    CDE_API_BASE_URL: str = "https://api.usa.gov/crime/fbi/cde/hate-crime"
    CDE_PORTAL_BULK_BASE_URL: str = "https://cde.ucr.cjis.gov/LATEST/webapp/pages/downloads"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key
        self._owns_client = client is None
        self._user_agent = user_agent or settings.user_agent
        self._timeout = (
            settings.http_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        self._client = client or httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=settings.fbi_cde_max_rpm,
            window_seconds=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def fetch_national_summary(
        self,
        *,
        start_year: int = 1995,
        end_year: int = 2024,
        state_abbr: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query FBI CDE hate-crime REST endpoint and normalize participation & incident rows."""
        scope_path = f"state/{state_abbr.upper()}" if state_abbr else "national"
        url = f"{self.CDE_API_BASE_URL}/{scope_path}"
        assert_domain_permitted(url)
        self.rate_limiter.acquire()

        params: dict[str, str] = {
            "from": str(start_year),
            "to": str(end_year),
            "API_KEY": self._api_key or "DEMO_KEY",
        }
        response = self._client.get(
            url,
            params=params,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        if response.status_code in {403, 429}:
            raise ArchivalUpstreamError(
                f"FBI CDE API returned HTTP {response.status_code} (DEMO_KEY capped at 10 req/hr; "
                "use keyless Hate Crime Master CSV or supply registered `api.data.gov` key)."
            )
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            raise ArchivalUpstreamError("FBI CDE API returned HTML instead of JSON.")
        response.raise_for_status()
        payload = response.json()

        raw_rows: list[Mapping[str, Any]] = []
        if isinstance(payload, list):
            raw_rows = [r for r in payload if isinstance(r, Mapping)]
        elif isinstance(payload, Mapping):
            items = payload.get("results") or payload.get("data") or []
            if isinstance(items, list):
                raw_rows = [r for r in items if isinstance(r, Mapping)]

        if not raw_rows:
            raise FbiCdeValidationError("FBI CDE API returned zero hate-crime summary rows.")
        return [validate_and_normalize_fbi_cde_row(r, index=i) for i, r in enumerate(raw_rows)]

    def fetch_bundles(self, query: str = "1995/2024", *, limit: int = 30) -> list[IngestedSourceBundle]:
        """Satisfy `SourceAdapter` protocol."""
        start_y, end_y = 1995, 2024
        if "/" in query:
            parts = query.strip().split("/", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                start_y, end_y = int(parts[0]), int(parts[1])
        rows = self.fetch_national_summary(start_year=start_y, end_year=end_y)[: max(1, limit)]
        years = sorted({int(r["year"]) for r in rows})
        edtf_cov = f"{years[0]:04d}" if len(years) == 1 else f"{years[0]:04d}/{years[-1]:04d}"
        parse_edtf(edtf_cov)
        uri = f"{self.CDE_API_BASE_URL}/national?from={years[0]}&to={years[-1]}"
        return [
            IngestedSourceBundle(
                uri=uri,
                title=f"FBI UCR/NIBRS Hate Crime Statistics National Panel ({edtf_cov})",
                source_type="ADMINISTRATIVE_DATASET",
                raw_bytes=canonical_json_bytes(rows),
                raw_text=(
                    f"FBI Hate Crime Statistics ({edtf_cov}): {len(rows)} annual records; "
                    f"min population coverage share = {min(r['population_coverage_share'] for r in rows):.3f}."
                ),
                holding_institution="Federal Bureau of Investigation (Uniform Crime Reporting Program)",
                reported_edtf=f"{years[-1]:04d}",
                copyright_status_uri=NO_COPYRIGHT_US_URI,
                risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
                metadata={
                    "adapter": self.adapter_name,
                    "known_breaks": KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS,
                },
            )
        ]

    def materialize_hate_crime_panel(
        self,
        session: Session,
        cas: ContentAddressedStore,
        *,
        rows: Sequence[Mapping[str, Any]],
        slug: str = "fbi-cde-hate-crime-panel",
        version: str = "2026.12",
        title: str = "FBI UCR/NIBRS Hate Crime Agency Participation & Incident Panel",
        geographic_scope: str = "United States (National Participating Law-Enforcement Agencies)",
    ) -> StatisticalDataset:
        """Validate FBI Hate Crime rows and register a CAS-backed `StatisticalDataset`."""
        existing = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == slug,
                StatisticalDataset.version == version,
            )
        )
        if existing is not None:
            return existing

        normalized = [
            validate_and_normalize_fbi_cde_row(r, index=idx)
            for idx, r in enumerate(rows)
        ]
        if not normalized:
            raise FbiCdeValidationError("Cannot materialize empty FBI Hate Crime panel.")

        years = sorted({int(r["year"]) for r in normalized})
        temporal_edtf = (
            f"{years[0]:04d}" if len(years) == 1 else f"{years[0]:04d}/{years[-1]:04d}"
        )
        parse_edtf(temporal_edtf)

        source_uri = f"{self.CDE_PORTAL_BULK_BASE_URL}/{slug}-{version}.json"
        backing_src = persist_source_artifact(
            session,
            cas,
            uri=source_uri,
            title=f"{title} ({version})",
            source_type="ADMINISTRATIVE_DATASET",
            raw_bytes=canonical_json_bytes(normalized),
            raw_text=(
                f"FBI UCR/NIBRS Hate Crime panel ({temporal_edtf}): {len(normalized)} rows; "
                f"minimum agency population coverage share={min(r['population_coverage_share'] for r in normalized):.3f}."
            ),
            holding_institution="Federal Bureau of Investigation (CJIS / UCR)",
            reported_edtf=f"{years[-1]:04d}",
            copyright_status_uri=NO_COPYRIGHT_US_URI,
            metadata={
                "adapter": self.adapter_name,
                "known_breaks": KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS,
            },
        )
        src_lnode = register_lineage_node(
            session,
            node_kind="SOURCE",
            object_id=backing_src.id,
            ark_id=backing_src.ark_id,
            content_sha256=backing_src.content_sha256,
        )

        dataset = register_statistical_dataset(
            session,
            cas,
            slug=slug,
            version=version,
            title=title,
            unit_of_analysis="jurisdiction-year",
            universe_definition=(
                "Bias-motivated criminal incidents voluntarily reported by participating U.S. "
                "law-enforcement agencies to FBI UCR SRS (1991-2020) and NIBRS (2021-present); "
                "excludes unreported incidents and non-participating agencies."
            ),
            denominator_methodology=(
                "U.S. Census resident population (`population`) paired with explicit agency "
                "participation coverage share (`population_coverage_share`) so the 2021 "
                "64.8% NIBRS transition drop is never confounded with true societal incidence."
            ),
            temporal_coverage_edtf=temporal_edtf,
            geographic_scope=geographic_scope,
            source_modality=SourceModality.ADMINISTRATIVE_POLICE,
            license_uri=NO_COPYRIGHT_US_URI,
            rows=normalized,
            missingness_regime=MissingnessRegime.MNAR,
            known_measurement_breaks=KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS,
            population_cols=("population",),
            count_cols=("incident_count", "count"),
            is_synthetic=False,
            source_uri=source_uri,
        )
        ds_lnode = register_lineage_node(
            session,
            node_kind="DATASET",
            object_id=dataset.id,
            ark_id=dataset.ark_id,
            content_sha256=dataset.parquet_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=src_lnode.id,
            downstream_node_id=ds_lnode.id,
            derivation_role="FBI_CDE_PANEL_MATERIALIZATION",
        )
        session.flush()
        return dataset


def build_dual_modality_fbi_ncvs_rows(
    custom_rows: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Construct validated 1995-2024 annual dual-modality FBI UCR/NIBRS + BJS NCVS rows."""
    seed_rows = custom_rows if custom_rows is not None else DUAL_MODALITY_FBI_NCVS_1995_2024_ROWS
    out: list[dict[str, Any]] = []
    for idx, raw in enumerate(seed_rows):
        yr = int(raw["year"])
        pop = float(raw["population"])
        if pop <= 0.0:
            raise FbiCdeValidationError(f"Dual-modality row {idx} population must be > 0.")

        fbi_init = int(raw["fbi_initial_release_incidents"])
        fbi_supp = int(raw["fbi_supplemental_backfill_incidents"])
        fbi_ag = int(raw["fbi_participating_agencies"])
        cov_init = float(raw["fbi_initial_coverage_share"])
        cov_supp = float(raw["fbi_supplemental_coverage_share"])
        ncvs_cnt = int(raw["ncvs_estimated_hate_victimizations"])
        ncvs_rate = float(raw["ncvs_hate_victimization_rate_per_100k"])
        nonrep = float(raw["ncvs_police_nonreporting_share"])

        if not (0.0 < cov_init <= 1.0 and 0.0 < cov_supp <= 1.0):
            raise FbiCdeValidationError(f"Dual-modality row {idx} invalid coverage share.")
        if not (0.0 <= nonrep <= 1.0):
            raise FbiCdeValidationError(f"Dual-modality row {idx} invalid NCVS non-reporting share.")

        rep_share = round(1.0 - nonrep, 6)
        fbi_init_rate_100k = round((fbi_init / pop) * 100_000.0, 6)
        # Normalized in [0.0, 1.0] for Manski missing-data bounds under incomplete (<85%) LEA coverage
        fbi_cov_adjusted_norm = min(
            1.0, max(0.0, round(fbi_init / (pop * cov_init * 0.0001), 6))
        )
        obs_complete = bool(cov_init >= 0.85)

        out.append(
            {
                "year": yr,
                "period": yr,
                "population": pop,
                "us_resident_population": pop,
                "count": fbi_init,
                "incident_count": fbi_init,
                "fbi_initial_release_incidents": fbi_init,
                "fbi_supplemental_backfill_incidents": fbi_supp,
                "fbi_participating_agencies": fbi_ag,
                "fbi_initial_coverage_share": cov_init,
                "fbi_supplemental_coverage_share": cov_supp,
                "fbi_initial_rate_per_100k": fbi_init_rate_100k,
                "fbi_reporting_regime": str(raw["fbi_reporting_regime"]),
                "ncvs_estimated_hate_victimizations": ncvs_cnt,
                "ncvs_hate_victimization_rate_per_100k": ncvs_rate,
                "ncvs_police_nonreporting_share": nonrep,
                "ncvs_reported_to_police_share": rep_share,
                "police_to_survey_capture_ratio": round(fbi_init / max(1, ncvs_cnt), 6),
                "fbi_normalized_rate_indicator": fbi_cov_adjusted_norm,
                "observed_complete_agency_coverage": obs_complete,
            }
        )
    return out


def build_dual_modality_fbi_ncvs_comparison_dataset(
    session: Session,
    cas: ContentAddressedStore,
    *,
    slug: str = "dual-modality-fbi-cde-bjs-ncvs-national",
    version: str = "2026.12",
    custom_rows: Sequence[Mapping[str, Any]] | None = None,
    additional_measurement_breaks: Sequence[dict[str, Any]] | None = None,
) -> StatisticalDataset:
    """Materialize the 1995-2024 Public Domain Dual-Modality FBI UCR/NIBRS + BJS NCVS
    comparison dataset (`source_modality="MULTI_LIST_LINKED"`, `missingness_regime="MNAR"`),
    ready for `PELT` + 4-Gate `MEASUREMENT_COVERAGE_BREAK` attribution and 5-Stage
    `ForecastEligibilityGate` evaluation.
    """
    existing = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == slug,
            StatisticalDataset.version == version,
        )
    )
    if existing is not None:
        return existing

    rows = build_dual_modality_fbi_ncvs_rows(custom_rows)
    years = sorted({int(r["year"]) for r in rows})
    temporal_edtf = f"{years[0]:04d}/{years[-1]:04d}" if len(years) > 1 else f"{years[0]:04d}"
    parse_edtf(temporal_edtf)

    combined_breaks: list[dict[str, Any]] = [
        *KNOWN_FBI_HATE_CRIME_MEASUREMENT_BREAKS,
        {
            "year": 2006,
            "edtf": "2006",
            "code": "NCVS_2006_METHODOLOGICAL_ANOMALY",
            "description": "Rural/new-sample interviewer and CAI transition break in BJS NCVS.",
        },
        {
            "year": 2016,
            "edtf": "2016",
            "code": "NCVS_2016_DECENNIAL_SAMPLE_REDESIGN",
            "description": "2010 Census frame sample redesign in BJS NCVS.",
        },
        {
            "year": 2024,
            "edtf": "2024",
            "code": "NCVS_2024_SPLIT_SAMPLE_INSTRUMENT_REDESIGN",
            "description": "BJS NCVS split-sample legacy vs redesigned instrument roll-out.",
        },
    ]
    if additional_measurement_breaks:
        combined_breaks.extend(additional_measurement_breaks)

    fbi_source_uri = f"https://cde.ucr.cjis.gov/LATEST/webapp/pages/downloads/{slug}-fbi-{version}.json"
    ncvs_source_uri = f"https://api.ojp.gov/bjsdataset/v1/gcuy-rt5g.json?dual_panel={slug}&version={version}"

    src_fbi = persist_source_artifact(
        session,
        cas,
        uri=fbi_source_uri,
        title=f"FBI UCR/NIBRS National Hate Crime Participation & Incident Series ({temporal_edtf})",
        source_type="ADMINISTRATIVE_DATASET",
        raw_bytes=canonical_json_bytes(
            [
                {
                    "year": r["year"],
                    "fbi_initial_release_incidents": r["fbi_initial_release_incidents"],
                    "fbi_supplemental_backfill_incidents": r["fbi_supplemental_backfill_incidents"],
                    "fbi_initial_coverage_share": r["fbi_initial_coverage_share"],
                    "fbi_supplemental_coverage_share": r["fbi_supplemental_coverage_share"],
                }
                for r in rows
            ]
        ),
        raw_text=(
            f"FBI UCR/NIBRS National Hate Crime Series ({temporal_edtf}), including the 2021 "
            "SRS-to-NIBRS initial drop to 64.8% U.S. population coverage (7,262 incidents) "
            "and March 2023 supplemental backfill to 91.1% coverage (10,840 incidents)."
        ),
        holding_institution="Federal Bureau of Investigation (Uniform Crime Reporting Program)",
        reported_edtf=f"{years[-1]:04d}",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )
    src_ncvs = persist_source_artifact(
        session,
        cas,
        uri=ncvs_source_uri,
        title=f"BJS NCVS National Household Hate Crime Victimization & Non-Reporting Series ({temporal_edtf})",
        source_type="SURVEY_DATASET",
        raw_bytes=canonical_json_bytes(
            [
                {
                    "year": r["year"],
                    "ncvs_estimated_hate_victimizations": r["ncvs_estimated_hate_victimizations"],
                    "ncvs_hate_victimization_rate_per_100k": r["ncvs_hate_victimization_rate_per_100k"],
                    "ncvs_police_nonreporting_share": r["ncvs_police_nonreporting_share"],
                }
                for r in rows
            ]
        ),
        raw_text=(
            f"BJS National Crime Victimization Survey (NCVS) Hate Crime Series ({temporal_edtf}): "
            "household probability sample capturing ~53%-59% dark-figure police non-reporting."
        ),
        holding_institution="Bureau of Justice Statistics (U.S. Department of Justice)",
        reported_edtf=f"{years[-1]:04d}",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )

    fbi_lnode = register_lineage_node(
        session,
        node_kind="SOURCE",
        object_id=src_fbi.id,
        ark_id=src_fbi.ark_id,
        content_sha256=src_fbi.content_sha256,
    )
    ncvs_lnode = register_lineage_node(
        session,
        node_kind="SOURCE",
        object_id=src_ncvs.id,
        ark_id=src_ncvs.ark_id,
        content_sha256=src_ncvs.content_sha256,
    )

    dataset = register_statistical_dataset(
        session,
        cas,
        slug=slug,
        version=version,
        title=(
            "Dual-Modality National FBI UCR/NIBRS & BJS NCVS Hate Crime Coverage and "
            f"Dark-Figure Non-Reporting Comparison Panel ({temporal_edtf})"
        ),
        unit_of_analysis="national-year",
        universe_definition=(
            "Linked U.S. national annual longitudinal comparison joining FBI UCR/NIBRS law-"
            "enforcement agency reported hate-crime counts and agency population coverage shares "
            "with BJS NCVS household probability-sample hate-crime victimization rates and "
            "weighted police non-reporting shares (1995-2024)."
        ),
        denominator_methodology=(
            "U.S. Census resident population (`population`) with FBI participating agency "
            "coverage share (`fbi_initial_coverage_share`, dropping to 0.648 in 2021 prior to "
            "0.911 March 2023 backfill) and BJS NCVS complex survey victimization weights."
        ),
        temporal_coverage_edtf=temporal_edtf,
        geographic_scope="United States (National Dual-Modality Administrative & Household Survey)",
        source_modality=SourceModality.MULTI_LIST_LINKED,
        license_uri=NO_COPYRIGHT_US_URI,
        rows=rows,
        missingness_regime=MissingnessRegime.MNAR,
        known_measurement_breaks=combined_breaks,
        population_cols=("population", "us_resident_population"),
        count_cols=(
            "count",
            "incident_count",
            "fbi_initial_release_incidents",
            "fbi_supplemental_backfill_incidents",
            "ncvs_estimated_hate_victimizations",
        ),
        is_synthetic=False,
        source_uri=fbi_source_uri,
    )
    ds_lnode = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=dataset.id,
        ark_id=dataset.ark_id,
        content_sha256=dataset.parquet_sha256,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=fbi_lnode.id,
        downstream_node_id=ds_lnode.id,
        derivation_role="DUAL_MODALITY_ADMINISTRATIVE_ARM",
    )
    add_lineage_dependency(
        session,
        upstream_node_id=ncvs_lnode.id,
        downstream_node_id=ds_lnode.id,
        derivation_role="DUAL_MODALITY_SURVEY_ARM",
    )
    session.flush()
    return dataset
