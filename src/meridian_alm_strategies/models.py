# SPDX-License-Identifier: Apache-2.0
"""Contract-compatible data structures for strategy consumers."""

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Mapping, Protocol


class TradableType(str, Enum):
    FIXED_LOAN = "FIXED_LOAN"
    FLOATING_LOAN = "FLOATING_LOAN"
    TREASURY_BOND = "TREASURY_BOND"
    MORTGAGE_MBS = "MORTGAGE_MBS"
    NMD = "NMD"
    TERM_CD = "TERM_CD"
    REPO = "REPO"
    REVERSE_REPO = "REVERSE_REPO"
    IR_SWAP = "IR_SWAP"
    CROSS_CURRENCY_SWAP = "CROSS_CURRENCY_SWAP"
    EXOTIC_CAP_FLOOR = "EXOTIC_CAP_FLOOR"
    STRUCTURED_NOTE = "STRUCTURED_NOTE"


class BenchmarkIndex(str, Enum):
    SOFR = "SOFR"
    TERM_SOFR_1M = "TERM_SOFR_1M"
    TERM_SOFR_3M = "TERM_SOFR_3M"
    TERM_SOFR_6M = "TERM_SOFR_6M"
    ESTR = "ESTR"
    EURIBOR_1M = "EURIBOR_1M"
    EURIBOR_3M = "EURIBOR_3M"
    EURIBOR_6M = "EURIBOR_6M"
    EURIBOR_12M = "EURIBOR_12M"
    SONIA = "SONIA"
    TONA = "TONA"
    CORRA = "CORRA"
    SARON = "SARON"
    AONIA = "AONIA"


class RepoRolloverFrequency(str, Enum):
    NONE = "NONE"
    OVERNIGHT = "OVERNIGHT"
    WEEKLY = "WEEKLY"
    MONTH_END = "MONTH_END"
    CUSTOM = "CUSTOM"


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


@dataclass(frozen=True)
class BusinessCalendar:
    calendar_id: str
    region: str
    source: str
    valid_from: date
    valid_through: date
    holiday_dates: frozenset[date] = frozenset()
    weekend_iso_days: tuple[int, ...] = (6, 7)

    def __post_init__(self) -> None:
        if not self.calendar_id.strip() or not self.region.strip() or not self.source.strip():
            raise ValueError("calendar identity, region, and source must not be empty")
        if self.valid_through < self.valid_from:
            raise ValueError("valid_through must be on or after valid_from")
        if any(day < self.valid_from or day > self.valid_through for day in self.holiday_dates):
            raise ValueError("holiday dates must be within the calendar coverage")
        if (
            len(set(self.weekend_iso_days)) != len(self.weekend_iso_days)
            or any(day < 1 or day > 7 for day in self.weekend_iso_days)
            or len(self.weekend_iso_days) == 7
        ):
            raise ValueError("weekend_iso_days must contain unique ISO weekdays from 1 to 7")

    def is_business_day(self, day: date) -> bool:
        if day < self.valid_from or day > self.valid_through:
            raise ValueError(
                f"date {day} is outside calendar {self.calendar_id} coverage"
            )
        return day.isoweekday() not in self.weekend_iso_days and day not in self.holiday_dates

    def adjust(self, day: date, convention: BusinessDayConvention) -> date:
        if convention is BusinessDayConvention.UNADJUSTED or self.is_business_day(day):
            return day
        direction = -1 if convention is BusinessDayConvention.PRECEDING else 1
        adjusted = self._find_business_day(day, direction)
        if (
            convention is BusinessDayConvention.MODIFIED_FOLLOWING
            and direction == 1
            and adjusted.month != day.month
        ):
            return self._find_business_day(day, -1)
        return adjusted

    def _find_business_day(self, day: date, direction: int) -> date:
        adjusted = day
        for _ in range(370):
            adjusted = date.fromordinal(adjusted.toordinal() + direction)
            if self.is_business_day(adjusted):
                return adjusted
        raise ValueError(f"calendar {self.calendar_id} has no business date within one year")


class BookingStatus(str, Enum):
    BOOKED = "BOOKED"
    SHADOW = "SHADOW"


@dataclass(frozen=True)
class BookPosition:
    id: str
    tradable_type: TradableType
    currency: str
    notional: float
    coupon_rate_pct: float
    maturity_years: float
    repricing_years: float
    benchmark_index: BenchmarkIndex = BenchmarkIndex.SOFR


@dataclass(frozen=True)
class StrategyContext:
    as_of_date: str
    knowledge_time_unix_ns: int
    source_sequence_start: int
    source_sequence_end: int
    market_rate_pct: float
    short_rate_delta_bps: float
    benchmark_rates_pct: Mapping[BenchmarkIndex, float] = field(default_factory=dict)


@dataclass(frozen=True)
class BehavioralParameters:
    mortgage_base_cpr_pct: float = 7.5
    refi_incentive_sensitivity: float = 1.35
    nmd_core_ratio_pct: float = 72.0
    nmd_pass_through_beta: float = 0.42
    nmd_decay_half_life_years: float = 4.5
    ftp_liquidity_spread_bps: float = 48.0


@dataclass(frozen=True)
class PositionScore:
    effective_cpr_pct: float | None = None
    core_ratio_pct: float | None = None
    effective_rate_pct: float | None = None
    ftp_rate_pct: float | None = None
    option_value: float | None = None


@dataclass(frozen=True)
class RepoTradeTerms:
    start_date: date
    maturity_date: date
    rollover_frequency: RepoRolloverFrequency
    rollover_period_days: int = 0
    haircut_pct: float = 0.0
    booking_status: BookingStatus = BookingStatus.BOOKED
    shadow_of_trade_id: str | None = None
    business_calendar_id: str | None = None
    business_day_convention: BusinessDayConvention = BusinessDayConvention.MODIFIED_FOLLOWING


@dataclass(frozen=True)
class RepoCashflow:
    period_start: date
    period_end: date
    interest_amount: float
    principal_amount: float
    collateral_market_value: float
    rollover: bool
    booking_status: BookingStatus


class AlmStrategy(Protocol):
    def score_position(
        self,
        position: BookPosition,
        context: StrategyContext,
        parameters: BehavioralParameters,
    ) -> PositionScore:
        """Return deterministic strategy outputs for one canonical position."""


def benchmark_rate_pct(
    index: BenchmarkIndex,
    context: StrategyContext,
) -> float:
    rate = context.benchmark_rates_pct.get(index)
    if rate is None and index is BenchmarkIndex.SOFR:
        rate = context.market_rate_pct
    if rate is None:
        raise ValueError(f"No fixing or curve rate provided for {index.value}")
    if rate != rate or rate in (float("inf"), float("-inf")):
        raise ValueError(f"Non-finite rate provided for {index.value}")
    return rate

