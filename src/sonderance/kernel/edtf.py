"""ISO 8601-2:2019 (Library of Congress EDTF Levels 0-2) parser, 4-bound fuzzy interval compiler,
and Generalized Allen's Interval Algebra (Definite & Possible topological relations).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

# Sentinel ordinals representing +/- unbounded historical horizons
NEG_INF_ORDINAL = -3_650_000  # ~ -10,000 CE
POS_INF_ORDINAL = 3_650_000   # ~ +10,000 CE


class DatePrecision(StrEnum):
    DAY = "DAY"
    MONTH = "MONTH"
    YEAR = "YEAR"
    DECADE = "DECADE"
    CENTURY = "CENTURY"
    OPEN = "OPEN"
    UNKNOWN = "UNKNOWN"


class SetSemantics(StrEnum):
    SINGLE = "SINGLE"
    CONTINUOUS_INTERVAL = "CONTINUOUS_INTERVAL"
    ONE_OF_SET = "ONE_OF_SET"
    ALL_OF_SET = "ALL_OF_SET"


class AllenModality(StrEnum):
    DEFINITE = "DEFINITE"
    POSSIBLE = "POSSIBLE"


class AllenRelation(StrEnum):
    BEFORE = "before"
    AFTER = "after"
    MEETS = "meets"
    MET_BY = "met_by"
    OVERLAPS = "overlaps"
    OVERLAPPED_BY = "overlapped_by"
    STARTS = "starts"
    STARTED_BY = "started_by"
    DURING = "during"
    CONTAINS = "contains"
    FINISHES = "finishes"
    FINISHED_BY = "finished_by"
    EQUALS = "equals"


class EDTFParseError(ValueError):
    """Raised when a string is not a valid supported ISO 8601-2:2019 EDTF expression."""


@dataclass(frozen=True, slots=True)
class FuzzyTemporalBounds:
    """Compiled 4-bound proleptic Gregorian day-ordinal representation of an EDTF expression.

    Notice how 4-bound intervals preserve the critical distinction between:
    - Continuous interval `1942-02/1945-09`:
        min_start=1942-02-01, max_start=1942-02-28, min_end=1945-09-01, max_end=1945-09-30
        (max_start < min_end: guaranteed active throughout [1942-03-01, 1945-08-31])
    - Level 2 One-of-a-set `[1942-02..1945-09]`:
        min_start=1942-02-01, max_start=1945-09-01, min_end=1942-02-28, max_end=1945-09-30
        (max_start > min_end: occurred in one unknown month inside the range)
    """

    raw_edtf: str
    min_start: int
    max_start: int
    min_end: int
    max_end: int
    precision: DatePrecision
    set_semantics: SetSemantics
    is_uncertain: bool = False
    is_approximate: bool = False
    start_unknown: bool = False
    end_unknown: bool = False
    start_open: bool = False
    end_open: bool = False

    def min_start_iso(self) -> str | None:
        if self.min_start <= NEG_INF_ORDINAL:
            return None
        return date.fromordinal(self.min_start).isoformat()

    def max_end_iso(self) -> str | None:
        if self.max_end >= POS_INF_ORDINAL:
            return None
        return date.fromordinal(self.max_end).isoformat()

    def guaranteed_core_days(self) -> int:
        """Minimum duration in days guaranteed to be covered (`0` for momentary or one-of-set)."""
        if self.max_start > self.min_end:
            return 0
        return self.min_end - self.max_start + 1


_COMPONENT_RE = re.compile(
    r"^(?P<lqual>[?~%]?)"
    r"(?P<year>[0-9X]{4})"
    r"(?:-(?P<mqual>[?~%]?)(?P<month>[0-9X]{2})"
    r"(?:-(?P<dqual>[?~%]?)(?P<day>[0-9X]{2}))?)?"
    r"(?P<rqual>[?~%]?)$"
)


def _last_day_of_month(year: int, month: int) -> int:
    if not (1 <= month <= 12):
        raise EDTFParseError(f"Invalid month {month} in year {year}")
    if not (1 <= year <= 9999):
        raise EDTFParseError(f"Year {year} outside supported proleptic Gregorian range [1..9999]")
    return calendar.monthrange(year, month)[1]


def _to_ordinal(year: int, month: int, day: int) -> int:
    max_day = _last_day_of_month(year, month)
    if not (1 <= day <= max_day):
        raise EDTFParseError(f"Invalid day {day} for {year:04d}-{month:02d}")
    return date(year, month, day).toordinal()


@dataclass(frozen=True, slots=True)
class _ParsedAtom:
    earliest_day: int
    latest_day: int
    precision: DatePrecision
    is_uncertain: bool
    is_approximate: bool
    is_point_granularity: bool  # True if single day, False if month/year/decade/century span


def _parse_atom(token: str) -> _ParsedAtom:
    text = token.strip()
    m = _COMPONENT_RE.match(text)
    if not m:
        raise EDTFParseError(f"Unsupported or malformed EDTF date component: {token!r}")

    quals = "".join(
        q for q in (m.group("lqual"), m.group("mqual"), m.group("dqual"), m.group("rqual")) if q
    )
    uncertain = ("?" in quals) or ("%" in quals)
    approximate = ("~" in quals) or ("%" in quals)

    y_raw = m.group("year")
    m_raw = m.group("month")
    d_raw = m.group("day")

    if "X" in y_raw:
        # Validate X only appears as trailing digits of year (e.g., 188X, 19XX)
        if not re.match(r"^[0-9]+X+$", y_raw):
            raise EDTFParseError(f"Invalid unspecified year pattern: {y_raw!r}")
        y_min = max(1, int(y_raw.replace("X", "0")))
        y_max = int(y_raw.replace("X", "9"))
        x_count = y_raw.count("X")
        prec = DatePrecision.DECADE if x_count == 1 else DatePrecision.CENTURY
    else:
        y_min = y_max = int(y_raw)
        if y_min < 1:
            raise EDTFParseError(f"Year must be >= 0001, got {y_raw!r}")
        prec = DatePrecision.YEAR

    if m_raw is None:
        return _ParsedAtom(
            earliest_day=_to_ordinal(y_min, 1, 1),
            latest_day=_to_ordinal(y_max, 12, 31),
            precision=prec,
            is_uncertain=uncertain,
            is_approximate=approximate,
            is_point_granularity=False,
        )

    if "X" in m_raw:
        if m_raw != "XX":
            raise EDTFParseError(f"Invalid unspecified month pattern: {m_raw!r}")
        m_min, m_max = 1, 12
        uncertain = True
        prec = DatePrecision.MONTH
    else:
        m_min = m_max = int(m_raw)
        prec = DatePrecision.MONTH

    if d_raw is None:
        return _ParsedAtom(
            earliest_day=_to_ordinal(y_min, m_min, 1),
            latest_day=_to_ordinal(y_max, m_max, _last_day_of_month(y_max, m_max)),
            precision=prec,
            is_uncertain=uncertain,
            is_approximate=approximate,
            is_point_granularity=False,
        )

    if "X" in d_raw:
        if d_raw != "XX":
            raise EDTFParseError(f"Invalid unspecified day pattern: {d_raw!r}")
        uncertain = True
        return _ParsedAtom(
            earliest_day=_to_ordinal(y_min, m_min, 1),
            latest_day=_to_ordinal(y_max, m_max, _last_day_of_month(y_max, m_max)),
            precision=DatePrecision.DAY,
            is_uncertain=uncertain,
            is_approximate=approximate,
            is_point_granularity=True,
        )

    day_num = int(d_raw)
    if y_min != y_max or m_min != m_max:
        # e.g., 188X-09-02: exact month/day across uncertain year
        return _ParsedAtom(
            earliest_day=_to_ordinal(y_min, m_min, day_num),
            latest_day=_to_ordinal(y_max, m_max, day_num),
            precision=DatePrecision.DAY,
            is_uncertain=True,
            is_approximate=approximate,
            is_point_granularity=True,
        )

    ord_day = _to_ordinal(y_min, m_min, day_num)
    return _ParsedAtom(
        earliest_day=ord_day,
        latest_day=ord_day,
        precision=DatePrecision.DAY,
        is_uncertain=uncertain,
        is_approximate=approximate,
        is_point_granularity=True,
    )


def parse_edtf(expression: str) -> FuzzyTemporalBounds:
    """Parse an ISO 8601-2:2019 EDTF Level 0-2 string into deterministic 4-bound fuzzy ordinals."""
    raw = expression.strip()
    if not raw:
        raise EDTFParseError("EDTF expression cannot be empty.")

    # 1. Level 2 Set Expressions: [a..b] (one-of-a-set) or {a..b} (all-of-a-set)
    if (raw.startswith("[") and raw.endswith("]")) or (raw.startswith("{") and raw.endswith("}")):
        is_one_of = raw.startswith("[")
        inner = raw[1:-1].strip()
        if ".." in inner and "," not in inner:
            left_s, right_s = inner.split("..", 1)
            left_atom = _parse_atom(left_s) if left_s else None
            right_atom = _parse_atom(right_s) if right_s else None
            if left_atom is None or right_atom is None:
                raise EDTFParseError(f"Bounded set endpoints required in {raw!r}")
            if left_atom.earliest_day > right_atom.latest_day:
                raise EDTFParseError(f"Set start exceeds set end in {raw!r}")
            if is_one_of:
                # [1942-02..1945-09]: one specific member occurred; max_start = start of last member,
                # min_end = end of first member!
                return FuzzyTemporalBounds(
                    raw_edtf=raw,
                    min_start=left_atom.earliest_day,
                    max_start=right_atom.earliest_day,
                    min_end=left_atom.latest_day,
                    max_end=right_atom.latest_day,
                    precision=left_atom.precision,
                    set_semantics=SetSemantics.ONE_OF_SET,
                    is_uncertain=True,
                    is_approximate=left_atom.is_approximate or right_atom.is_approximate,
                )
            else:
                # {1942-02..1945-09}: all members of set
                return FuzzyTemporalBounds(
                    raw_edtf=raw,
                    min_start=left_atom.earliest_day,
                    max_start=left_atom.latest_day,
                    min_end=right_atom.earliest_day,
                    max_end=right_atom.latest_day,
                    precision=left_atom.precision,
                    set_semantics=SetSemantics.ALL_OF_SET,
                    is_uncertain=left_atom.is_uncertain or right_atom.is_uncertain,
                    is_approximate=left_atom.is_approximate or right_atom.is_approximate,
                )
        elif "," in inner:
            members = [_parse_atom(part) for part in inner.split(",") if part.strip()]
            if len(members) < 2:
                raise EDTFParseError(f"Set expression must have >=2 members: {raw!r}")
            members_sorted = sorted(members, key=lambda a: a.earliest_day)
            first_m, last_m = members_sorted[0], members_sorted[-1]
            return FuzzyTemporalBounds(
                raw_edtf=raw,
                min_start=first_m.earliest_day,
                max_start=last_m.earliest_day if is_one_of else first_m.latest_day,
                min_end=first_m.latest_day if is_one_of else last_m.earliest_day,
                max_end=last_m.latest_day,
                precision=first_m.precision,
                set_semantics=SetSemantics.ONE_OF_SET if is_one_of else SetSemantics.ALL_OF_SET,
                is_uncertain=is_one_of or any(m.is_uncertain for m in members),
                is_approximate=any(m.is_approximate for m in members),
            )
        raise EDTFParseError(f"Unsupported EDTF set syntax: {raw!r}")

    # 2. Level 0/1/2 Continuous Interval: start/end
    if "/" in raw:
        parts = raw.split("/")
        if len(parts) != 2:
            raise EDTFParseError(f"Interval must contain exactly one '/': {raw!r}")
        start_s, end_s = parts[0].strip(), parts[1].strip()

        start_unknown = start_s == ""
        start_open = start_s == ".."
        end_unknown = end_s == ""
        end_open = end_s == ".."

        if (start_unknown or start_open) and (end_unknown or end_open):
            raise EDTFParseError(f"Interval cannot have both endpoints unbounded: {raw!r}")

        if start_unknown or start_open:
            end_atom = _parse_atom(end_s)
            return FuzzyTemporalBounds(
                raw_edtf=raw,
                min_start=NEG_INF_ORDINAL,
                max_start=end_atom.earliest_day,
                min_end=end_atom.earliest_day,
                max_end=end_atom.latest_day,
                precision=end_atom.precision,
                set_semantics=SetSemantics.CONTINUOUS_INTERVAL,
                is_uncertain=True if start_unknown else end_atom.is_uncertain,
                is_approximate=end_atom.is_approximate,
                start_unknown=start_unknown,
                start_open=start_open,
            )

        if end_unknown or end_open:
            start_atom = _parse_atom(start_s)
            return FuzzyTemporalBounds(
                raw_edtf=raw,
                min_start=start_atom.earliest_day,
                max_start=start_atom.latest_day,
                min_end=start_atom.earliest_day,
                max_end=POS_INF_ORDINAL,
                precision=start_atom.precision,
                set_semantics=SetSemantics.CONTINUOUS_INTERVAL,
                is_uncertain=True if end_unknown else start_atom.is_uncertain,
                is_approximate=start_atom.is_approximate,
                end_unknown=end_unknown,
                end_open=end_open,
            )

        start_atom = _parse_atom(start_s)
        end_atom = _parse_atom(end_s)
        if start_atom.earliest_day > end_atom.latest_day:
            raise EDTFParseError(
                f"Interval start ({start_s}) occurs after interval end ({end_s})."
            )
        return FuzzyTemporalBounds(
            raw_edtf=raw,
            min_start=start_atom.earliest_day,
            max_start=start_atom.latest_day,
            min_end=end_atom.earliest_day,
            max_end=end_atom.latest_day,
            precision=(
                DatePrecision.DAY
                if start_atom.precision == DatePrecision.DAY
                and end_atom.precision == DatePrecision.DAY
                else DatePrecision.MONTH
                if DatePrecision.MONTH in (start_atom.precision, end_atom.precision)
                else DatePrecision.YEAR
            ),
            set_semantics=SetSemantics.CONTINUOUS_INTERVAL,
            is_uncertain=start_atom.is_uncertain or end_atom.is_uncertain,
            is_approximate=start_atom.is_approximate or end_atom.is_approximate,
        )

    # 3. Single Date / Reduced Precision Expression (e.g., `1885-09-02`, `1921-05~`, `188X`)
    atom = _parse_atom(raw)
    # For a single date at reduced precision (e.g. `1921-05~`), an instantaneous or brief event
    # occurred somewhere within [earliest_day, latest_day]: min_start = earliest, max_start = latest,
    # min_end = earliest, max_end = latest.
    return FuzzyTemporalBounds(
        raw_edtf=raw,
        min_start=atom.earliest_day,
        max_start=atom.latest_day,
        min_end=atom.earliest_day,
        max_end=atom.latest_day,
        precision=atom.precision,
        set_semantics=SetSemantics.SINGLE,
        is_uncertain=atom.is_uncertain,
        is_approximate=atom.is_approximate,
    )


# ---------------------------------------------------------------------------
# Generalized Allen's Interval Algebra over 4-Bound Fuzzy Intervals
# ---------------------------------------------------------------------------

def definitely_before(a: FuzzyTemporalBounds, b: FuzzyTemporalBounds) -> bool:
    """True iff every valid realization of `a` finishes strictly before `b` starts."""
    return a.max_end < b.min_start


def possibly_before(a: FuzzyTemporalBounds, b: FuzzyTemporalBounds) -> bool:
    """True iff there exist valid realizations of `a` and `b` where `a` finishes before `b` starts."""
    return a.min_end < b.max_start


def definitely_during(a: FuzzyTemporalBounds, b: FuzzyTemporalBounds) -> bool:
    """True iff every valid realization of `a` lies strictly inside every valid realization of `b`."""
    return (b.max_start < b.min_end) and (a.min_start > b.max_start) and (a.max_end < b.min_end)


def possibly_overlaps_or_cooccurs(a: FuzzyTemporalBounds, b: FuzzyTemporalBounds) -> bool:
    """True iff the outer uncertainty envelopes of `a` and `b` intersect at least one day."""
    return (a.min_start <= b.max_end) and (b.min_start <= a.max_end)


def definitely_cooccurs(a: FuzzyTemporalBounds, b: FuzzyTemporalBounds) -> bool:
    """True iff both `a` and `b` have guaranteed cores that intersect."""
    if a.max_start > a.min_end or b.max_start > b.min_end:
        # Momentary exact-day equality check
        return (
            a.min_start == a.max_end == b.min_start == b.max_end
        )
    return max(a.max_start, b.max_start) <= min(a.min_end, b.min_end)


def evaluate_allen_relations(
    a: FuzzyTemporalBounds, b: FuzzyTemporalBounds
) -> dict[str, list[AllenRelation]]:
    """Evaluate definite and possible Allen topological relations between `a` and `b`."""
    definite: list[AllenRelation] = []
    possible: list[AllenRelation] = []

    if definitely_before(a, b):
        definite.append(AllenRelation.BEFORE)
    if possibly_before(a, b):
        possible.append(AllenRelation.BEFORE)

    if definitely_before(b, a):
        definite.append(AllenRelation.AFTER)
    if possibly_before(b, a):
        possible.append(AllenRelation.AFTER)

    if a.min_end == a.max_end and b.min_start == b.max_start and a.max_end + 1 == b.min_start:
        definite.append(AllenRelation.MEETS)
    if a.min_end + 1 <= b.max_start and b.min_start <= a.max_end + 1:
        possible.append(AllenRelation.MEETS)

    if b.min_end == b.max_end and a.min_start == a.max_start and b.max_end + 1 == a.min_start:
        definite.append(AllenRelation.MET_BY)
    if b.min_end + 1 <= a.max_start and a.min_start <= b.max_end + 1:
        possible.append(AllenRelation.MET_BY)

    if definitely_during(a, b):
        definite.append(AllenRelation.DURING)
    if (a.max_start > b.min_start) and (a.min_end < b.max_end):
        possible.append(AllenRelation.DURING)

    if definitely_during(b, a):
        definite.append(AllenRelation.CONTAINS)
    if (b.max_start > a.min_start) and (b.min_end < a.max_end):
        possible.append(AllenRelation.CONTAINS)

    if (
        a.min_start == a.max_start == b.min_start == b.max_start
        and a.min_end == a.max_end == b.min_end == b.max_end
    ):
        definite.append(AllenRelation.EQUALS)
    if possibly_overlaps_or_cooccurs(a, b):
        possible.append(AllenRelation.OVERLAPS)
        if (
            max(a.min_start, b.min_start) <= min(a.max_start, b.max_start)
            and max(a.min_end, b.min_end) <= min(a.max_end, b.max_end)
        ):
            possible.append(AllenRelation.EQUALS)

    return {
        AllenModality.DEFINITE.value: definite,
        AllenModality.POSSIBLE.value: possible,
    }
