# SPDX-License-Identifier: Apache-2.0
import unittest

from meridian_alm_strategies import (
    BaselineBehavioralStrategy,
    BehavioralParameters,
    BachelierCapFloorPricer,
    BookPosition,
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


if __name__ == "__main__":
    unittest.main()

