# SPDX-License-Identifier: Apache-2.0
"""Contract-compatible data structures for strategy consumers."""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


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


@dataclass(frozen=True)
class BookPosition:
    id: str
    tradable_type: TradableType
    currency: str
    notional: float
    coupon_rate_pct: float
    maturity_years: float
    repricing_years: float


@dataclass(frozen=True)
class StrategyContext:
    as_of_date: str
    knowledge_time_unix_ns: int
    source_sequence_start: int
    source_sequence_end: int
    market_rate_pct: float
    short_rate_delta_bps: float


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


class AlmStrategy(Protocol):
    def score_position(
        self,
        position: BookPosition,
        context: StrategyContext,
        parameters: BehavioralParameters,
    ) -> PositionScore:
        """Return deterministic strategy outputs for one canonical position."""

