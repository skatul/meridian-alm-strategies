# SPDX-License-Identifier: Apache-2.0
import unittest
from datetime import date

from meridian_alm_strategies import (
    BookingStatus,
    BusinessCalendar,
    BaselineBehavioralStrategy,
    BenchmarkIndex,
    BehavioralParameters,
    BachelierCapFloorPricer,
    BookPosition,
    RepoCashflowProjector,
    RepoRolloverFrequency,
    RepoTradeTerms,
    StrategyContext,
    TradableType,
)


def context() -> StrategyContext:
    return StrategyContext(
        as_of_date="2026-12-11",
        knowledge_time_unix_ns=1_000,
        source_sequence_start=1,
        source_sequence_end=10,
        market_rate_pct=4.0,
        short_rate_delta_bps=100.0,
        benchmark_rates_pct={
            BenchmarkIndex.SOFR: 4.0,
            BenchmarkIndex.TERM_SOFR_1M: 4.1,
            BenchmarkIndex.TERM_SOFR_3M: 4.2,
            BenchmarkIndex.EURIBOR_3M: 2.8,
        },
    )


class StrategyTests(unittest.TestCase):
    def test_cpr_is_bounded_and_reacts_to_refinancing_incentive(self):
        parameters = BehavioralParameters()
        low = BaselineBehavioralStrategy.compute_cpr(3.0, 5.0, parameters)
        high = BaselineBehavioralStrategy.compute_cpr(6.0, 3.0, parameters)

        self.assertGreaterEqual(low, 2.0)
        self.assertLessEqual(high, 48.0)
        self.assertGreater(high, low)

    def test_nmd_score_applies_beta_and_core_ratio(self):
        position = BookPosition(
            id="nmd-1",
            tradable_type=TradableType.NMD,
            currency="USD",
            notional=100.0,
            coupon_rate_pct=1.0,
            maturity_years=5.0,
            repricing_years=0.25,
        )
        result = BaselineBehavioralStrategy().score_position(
            position,
            context(),
            BehavioralParameters(),
        )

        self.assertEqual(result.core_ratio_pct, 72.0)
        self.assertAlmostEqual(result.effective_rate_pct, 1.42)

    def test_ftp_is_zero_at_zero_tenor_and_increases_with_tenor(self):
        short = BaselineBehavioralStrategy.matched_maturity_ftp(4.0, 0.0, 48.0)
        long = BaselineBehavioralStrategy.matched_maturity_ftp(4.0, 10.0, 48.0)

        self.assertEqual(short, 4.0)
        self.assertGreater(long, short)

    def test_bachelier_cap_has_positive_value(self):
        position = BookPosition(
            id="cap-1",
            tradable_type=TradableType.EXOTIC_CAP_FLOOR,
            currency="USD",
            notional=1_000.0,
            coupon_rate_pct=4.75,
            maturity_years=5.0,
            repricing_years=0.25,
        )
        result = BachelierCapFloorPricer().price(position, context())

        self.assertIsNotNone(result.option_value)
        self.assertGreater(result.option_value, 0.0)

    def test_term_sofr_is_not_substituted_with_overnight_sofr(self):
        context_without_term_fixing = StrategyContext(
            as_of_date="2026-12-11",
            knowledge_time_unix_ns=1_000,
            source_sequence_start=1,
            source_sequence_end=10,
            market_rate_pct=4.0,
            short_rate_delta_bps=0.0,
        )
        position = BookPosition(
            id="repo-1",
            tradable_type=TradableType.REPO,
            currency="USD",
            notional=100.0,
            coupon_rate_pct=0.0,
            maturity_years=0.25,
            repricing_years=0.25,
            benchmark_index=BenchmarkIndex.TERM_SOFR_3M,
        )

        with self.assertRaisesRegex(ValueError, "TERM_SOFR_3M"):
            BaselineBehavioralStrategy().score_position(
                position,
                context_without_term_fixing,
                BehavioralParameters(),
            )

    def test_month_end_repo_rolls_and_pays_principal_at_final_maturity(self):
        position = BookPosition(
            id="repo-monthly",
            tradable_type=TradableType.REPO,
            currency="USD",
            notional=100.0,
            coupon_rate_pct=0.0,
            maturity_years=0.2,
            repricing_years=1 / 12,
            benchmark_index=BenchmarkIndex.TERM_SOFR_1M,
        )
        terms = RepoTradeTerms(
            start_date=date(2025, 1, 15),
            maturity_date=date(2025, 4, 15),
            rollover_frequency=RepoRolloverFrequency.MONTH_END,
            haircut_pct=2.0,
        )

        flows = RepoCashflowProjector().project(
            position, terms, context(), spread_bps=25.0
        )

        self.assertEqual(
            [flow.period_end for flow in flows],
            [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31), date(2025, 4, 15)],
        )
        self.assertTrue(all(flow.rollover for flow in flows[:-1]))
        self.assertFalse(flows[-1].rollover)
        self.assertEqual(flows[-1].principal_amount, 100.0)
        self.assertAlmostEqual(flows[0].collateral_market_value, 100 / 0.98)

    def test_shadow_repo_is_excluded_unless_requested(self):
        position = BookPosition(
            id="repo-shadow",
            tradable_type=TradableType.REVERSE_REPO,
            currency="USD",
            notional=100.0,
            coupon_rate_pct=0.0,
            maturity_years=1 / 365,
            repricing_years=1 / 365,
        )
        terms = RepoTradeTerms(
            start_date=date(2025, 1, 1),
            maturity_date=date(2025, 1, 2),
            rollover_frequency=RepoRolloverFrequency.OVERNIGHT,
            booking_status=BookingStatus.SHADOW,
        )
        projector = RepoCashflowProjector()

        self.assertEqual(projector.project(position, terms, context(), 0.0), [])
        projected = projector.project(
            position, terms, context(), 0.0, include_shadow=True
        )
        self.assertEqual(len(projected), 1)
        self.assertIs(projected[0].booking_status, BookingStatus.SHADOW)

    def test_repo_rolls_use_the_selected_regional_holiday_calendar(self):
        position = BookPosition(
            id="repo-regional",
            tradable_type=TradableType.REPO,
            currency="USD",
            notional=100.0,
            coupon_rate_pct=0.0,
            maturity_years=6 / 365,
            repricing_years=1 / 365,
        )
        terms = RepoTradeTerms(
            start_date=date(2026, 1, 16),
            maturity_date=date(2026, 1, 22),
            rollover_frequency=RepoRolloverFrequency.OVERNIGHT,
            business_calendar_id="USD-NY",
        )
        calendars = {
            "USD-NY": BusinessCalendar(
                calendar_id="USD-NY",
                region="US-NY",
                source="test-fixture",
                valid_from=date(2026, 1, 1),
                valid_through=date(2026, 12, 31),
                holiday_dates=frozenset({date(2026, 1, 19)}),
            ),
            "GBP-LON": BusinessCalendar(
                calendar_id="GBP-LON",
                region="UK-LON",
                source="test-fixture",
                valid_from=date(2026, 1, 1),
                valid_through=date(2026, 12, 31),
            ),
        }

        us_flows = RepoCashflowProjector().project(
            position, terms, context(), 0.0, business_calendars=calendars
        )
        uk_terms = RepoTradeTerms(
            start_date=terms.start_date,
            maturity_date=terms.maturity_date,
            rollover_frequency=terms.rollover_frequency,
            business_calendar_id="GBP-LON",
        )
        uk_flows = RepoCashflowProjector().project(
            position, uk_terms, context(), 0.0, business_calendars=calendars
        )

        self.assertEqual(us_flows[0].period_end, date(2026, 1, 20))
        self.assertEqual(uk_flows[0].period_end, date(2026, 1, 19))
        self.assertEqual(us_flows[-1].principal_amount, position.notional)
        self.assertEqual(uk_flows[-1].principal_amount, position.notional)
        with self.assertRaisesRegex(ValueError, "No business calendar provided"):
            RepoCashflowProjector().project(position, terms, context(), 0.0)


if __name__ == "__main__":
    unittest.main()

