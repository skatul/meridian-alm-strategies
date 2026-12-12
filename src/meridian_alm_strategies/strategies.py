# SPDX-License-Identifier: Apache-2.0
"""Baseline, auditable strategies for Meridian ALM."""

import math

from .models import (
    BehavioralParameters,
    BookPosition,
    PositionScore,
    StrategyContext,
    TradableType,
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
                context.market_rate_pct,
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

