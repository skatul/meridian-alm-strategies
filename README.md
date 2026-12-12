# Meridian ALM Strategies

Open-core Python strategy SDK for Meridian ALM.

## Scope

The package provides typed strategy inputs and outputs, benchmark-specific CPR/NMD behavior, matched-maturity FTP, a Bachelier cap/floor baseline, and repo/reverse-repo cashflow projection. It does not contain Enterprise model calibration, proprietary ML, or bank-specific parameters.

The SDK intentionally has no runtime dependencies. Core consumers can call strategies in-process or through a versioned gRPC adapter while preserving the bitemporal coordinate in every request. Supported benchmark identifiers include overnight and 1M/3M/6M Term SOFR, €STR, Euribor tenors, SONIA, TONA, CORRA, SARON, and AONIA. A requested index must have its own rate input; the SDK will not silently substitute overnight SOFR for Term SOFR.

Repo terms model overnight, weekly, month-end, custom-tenor, and non-rolling maturity. A trade can select a region-specific `BusinessCalendar` with explicit weekends, source, holiday dates, validity window, and a following/modified-following/preceding/unadjusted convention. The projector requires the referenced calendar and errors when dates extend beyond its coverage; it never substitutes another region's calendar. Calendar providers must keep the supplied holiday data current. Shadow bookings are omitted from projected cashflows unless explicitly included and remain labeled as shadow in results.

## Contract

`BookPosition`, `StrategyContext`, and `BehavioralParameters` mirror the canonical `meridian.alm.v1` contract. Generated protobuf classes may replace these dataclasses in a transport adapter, but field semantics and versioning must remain compatible.

## Validation

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

The Bachelier implementation is a baseline for testing and demonstration only. Repo projections use simple ACT/360 interest and do not replace agreement-specific settlement, margin, substitution, or legal-netting rules. Production valuation requires independently validated models and calibrated market data.

## Contributing

Install the repository hooks before making changes:

```bash
./scripts/install-hooks.sh
git switch -c feat/my-change
```

Direct commits and pushes to `main` are blocked locally and through the branch ruleset. Use Conventional Commit messages and sign commits with `git commit -s`.

## License

Apache License 2.0.

