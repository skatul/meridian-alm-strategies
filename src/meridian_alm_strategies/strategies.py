# SPDX-License-Identifier: Apache-2.0
"""Baseline, auditable strategies for Meridian ALM."""

import math
import calendar
from datetime import date, timedelta

from .models import (
    BookingStatus,
    BusinessCalendar,
    BehavioralParameters,
    BookPosition,
    PositionScore,
    RepoCashflow,
    RepoRolloverFrequency,
    RepoTradeTerms,
    StrategyContext,
    TradableType,
    benchmark_rate_pct,
)


def _normal_cdf(value: float) -> float:
    return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))


def _normal_pdf(value: float) -> float:
    return math.exp(-0.5 * value * value) / math.sqrt(2.0 * math.pi)


class BaselineBehavioralStrategy:
    """CPR, NMD, and matched-maturity FTP baseline models."""

    def score_position(
        self,
        position: BookPosition,
        context: StrategyContext,
        parameters: BehavioralParameters,
    ) -> PositionScore:
        if position.tradable_type is TradableType.MORTGAGE_MBS:
            return PositionScore(
                effective_cpr_pct=self.compute_cpr(
                    position.coupon_rate_pct,
                    context.market_rate_pct,
                    parameters,
                )
            )

        if position.tradable_type is TradableType.NMD:
            effective_rate = max(
                0.05,
                position.coupon_rate_pct
                + context.short_rate_delta_bps / 100.0
                * parameters.nmd_pass_through_beta,
            )
            return PositionScore(
                core_ratio_pct=parameters.nmd_core_ratio_pct,
                effective_rate_pct=effective_rate,
            )

        return PositionScore(
            ftp_rate_pct=self.matched_maturity_ftp(
                benchmark_rate_pct(position.benchmark_index, context),
                position.maturity_years,
                parameters.ftp_liquidity_spread_bps,
            )
        )

    @staticmethod
    def compute_cpr(
        coupon_pct: float,
        market_rate_pct: float,
        parameters: BehavioralParameters,
    ) -> float:
        if not all(
            math.isfinite(value)
            for value in (
                coupon_pct,
                market_rate_pct,
                parameters.refi_incentive_sensitivity,
            )
        ):
            raise ValueError("CPR inputs must be finite")
        incentive = coupon_pct - market_rate_pct - 0.35
        sigmoid = 1.0 / (1.0 + math.exp(-2.1 * incentive))
        extra = (
            26.0
            * parameters.refi_incentive_sensitivity
            * sigmoid
        )
        return min(48.0, max(2.0, parameters.mortgage_base_cpr_pct + extra))

    @staticmethod
    def matched_maturity_ftp(
        zero_rate_pct: float,
        tenor_years: float,
        liquidity_spread_bps: float,
    ) -> float:
        if tenor_years < 0.0 or not math.isfinite(tenor_years):
            raise ValueError("tenor_years must be finite and non-negative")
        if not math.isfinite(zero_rate_pct) or not math.isfinite(liquidity_spread_bps):
            raise ValueError("FTP inputs must be finite")
        term_liquidity_bps = liquidity_spread_bps * (
            1.0 - math.exp(-tenor_years / 3.5)
        )
        return zero_rate_pct + term_liquidity_bps / 100.0


class BachelierCapFloorPricer:
    """Normal-volatility cap/floor baseline, not a production exotic model."""

    def price(
        self,
        position: BookPosition,
        context: StrategyContext,
        normal_volatility: float = 0.0085,
    ) -> PositionScore:
        if position.tradable_type is not TradableType.EXOTIC_CAP_FLOOR:
            raise ValueError("BachelierCapFloorPricer requires an exotic cap/floor")
        if normal_volatility <= 0.0 or not math.isfinite(normal_volatility):
            raise ValueError("normal_volatility must be positive and finite")

        strike = position.coupon_rate_pct / 100.0
        forward = max(0.001, context.market_rate_pct / 100.0)
        maturity = max(0.05, position.maturity_years)
        vol_sqrt_t = normal_volatility * math.sqrt(maturity)
        standardized_distance = (forward - strike) / vol_sqrt_t
        expected_payoff = (
            (forward - strike) * _normal_cdf(standardized_distance)
            + vol_sqrt_t * _normal_pdf(standardized_distance)
        )
        discount_factor = math.exp(-forward * maturity)
        option_value = (
            position.notional
            * maturity
            * 0.45
            * expected_payoff
            * discount_factor
        )
        return PositionScore(option_value=option_value)


class RepoCashflowProjector:
    """Project repo or reverse-repo rolls against the referenced benchmark."""

    def project(
        self,
        position: BookPosition,
        terms: RepoTradeTerms,
        context: StrategyContext,
        spread_bps: float,
        include_shadow: bool = False,
        business_calendars: dict[str, BusinessCalendar] | None = None,
    ) -> list[RepoCashflow]:
        if position.tradable_type not in (TradableType.REPO, TradableType.REVERSE_REPO):
            raise ValueError("RepoCashflowProjector requires a repo or reverse repo")
        if terms.maturity_date <= terms.start_date:
            raise ValueError("maturity_date must be after start_date")
        if not math.isfinite(position.notional) or position.notional < 0:
            raise ValueError("notional must be finite and non-negative")
        if not math.isfinite(spread_bps):
            raise ValueError("spread_bps must be finite")
        if not 0.0 <= terms.haircut_pct < 100.0:
            raise ValueError("haircut_pct must be in [0, 100)")
        if terms.booking_status is BookingStatus.SHADOW and not include_shadow:
            return []

        calendar = None
        if terms.business_calendar_id:
            calendar = (business_calendars or {}).get(terms.business_calendar_id)
            if calendar is None:
                raise ValueError(
                    f"No business calendar provided for {terms.business_calendar_id}"
                )
        raw_start = terms.start_date
        raw_maturity = terms.maturity_date
        start = calendar.adjust(raw_start, terms.business_day_convention) if calendar else raw_start
        maturity = (
            calendar.adjust(raw_maturity, terms.business_day_convention)
            if calendar
            else raw_maturity
        )
        if maturity <= start:
            raise ValueError("business-day adjustment makes repo maturity non-positive")

        annual_rate = benchmark_rate_pct(position.benchmark_index, context) + spread_bps / 100.0
        flows: list[RepoCashflow] = []
        period_start = start
        schedule_date = start

        while period_start < maturity:
            rolled_date = self._next_roll_date(schedule_date, terms)
            schedule_date = rolled_date
            if rolled_date >= raw_maturity:
                adjusted_roll = maturity
            elif calendar:
                adjusted_roll = calendar.adjust(
                    rolled_date, terms.business_day_convention
                )
            else:
                adjusted_roll = rolled_date
            period_end = min(adjusted_roll, maturity)
            if period_end <= period_start and period_end < maturity:
                continue
            if period_start >= maturity:
                break
            days = (period_end - period_start).days
            final = period_end == maturity
            flows.append(
                RepoCashflow(
                    period_start=period_start,
                    period_end=period_end,
                    interest_amount=position.notional * annual_rate / 100.0 * days / 360.0,
                    principal_amount=position.notional if final else 0.0,
                    collateral_market_value=position.notional / (1.0 - terms.haircut_pct / 100.0),
                    rollover=not final,
                    booking_status=terms.booking_status,
                )
            )
            period_start = period_end

        return flows

    @staticmethod
    def _next_roll_date(current: date, terms: RepoTradeTerms) -> date:
        if terms.rollover_frequency is RepoRolloverFrequency.NONE:
            return terms.maturity_date
        if terms.rollover_frequency is RepoRolloverFrequency.OVERNIGHT:
            return current + timedelta(days=1)
        if terms.rollover_frequency is RepoRolloverFrequency.WEEKLY:
            return current + timedelta(days=7)
        if terms.rollover_frequency is RepoRolloverFrequency.CUSTOM:
            if terms.rollover_period_days <= 0:
                raise ValueError("custom rollover_period_days must be positive")
            return current + timedelta(days=terms.rollover_period_days)
        if terms.rollover_frequency is RepoRolloverFrequency.MONTH_END:
            current_month_end = calendar.monthrange(current.year, current.month)[1]
            if current.day < current_month_end:
                return date(current.year, current.month, current_month_end)
            year = current.year + (current.month == 12)
            month = 1 if current.month == 12 else current.month + 1
            return date(year, month, calendar.monthrange(year, month)[1])
        raise ValueError(f"Unsupported rollover frequency: {terms.rollover_frequency}")

