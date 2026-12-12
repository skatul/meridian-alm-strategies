# Meridian ALM Strategies

Open-core Python strategy SDK for Meridian ALM.

## Scope

The package provides typed strategy inputs and outputs, baseline CPR/NMD behavior, matched-maturity FTP, and a Bachelier cap/floor baseline. It does not contain Enterprise model calibration, proprietary ML, or bank-specific parameters.

The SDK intentionally has no runtime dependencies. Core consumers can call strategies in-process or through a versioned gRPC adapter while preserving the bitemporal coordinate in every request.

## Contract

`BookPosition`, `StrategyContext`, and `BehavioralParameters` mirror the canonical `meridian.alm.v1` contract. Generated protobuf classes may replace these dataclasses in a transport adapter, but field semantics and versioning must remain compatible.

## Validation

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

The Bachelier implementation is a baseline for testing and demonstration only. Production exotic pricing requires an independently validated model, calibration provenance, and appropriate model-risk controls.

## Contributing

Install the repository hooks before making changes:

```bash
./scripts/install-hooks.sh
git switch -c feat/my-change
```

Direct commits and pushes to `main` are blocked locally and through the branch ruleset. Use Conventional Commit messages and sign commits with `git commit -s`.

## License

Apache License 2.0.

