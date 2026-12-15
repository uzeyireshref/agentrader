# Exchange development source map

This is an Agentrader development workflow assembled from the project's research. It is not an official Binance skill and does not install a trading CLI.

## Preferred references

- [Current USD-M trade contracts](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order) and [symbol filters](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Exchange-Information). Check the applicable product and endpoint before interpreting SDK examples.

- [Official Binance Python connector](https://github.com/binance/binance-connector-python/tree/6a75e7e5744904380ab0bfbd0bd3433b997010f5): REST/WS parameter and response models. Initial research pins this commit. Review current upstream changes for new work.
- [Official Spot contracts](https://github.com/binance/binance-spot-api-docs/tree/e5f8489162e79fa1da6d0ea3ded3ce810b3637a0): filters, order lists, cancel-replace, keep-priority amend, SOR and user streams.
- [Official Postman collections](https://github.com/binance/binance-api-postman/tree/1856d66cecd544191a01d60cdfbd99900d310547): request examples. An enabled/disabled example parameter is not a reliable required/optional declaration.
- [CM/UM integration notice](https://developers.binance.com/en/docs/products/derivatives-trading-coin-futures/Important-CM-UM-Integration-Notice): shared account effects and algo migration. The research found SDK lag. Do not infer missing CM algo limits from UM limits.

## Implementation examples

- [Nautilus Binance adapters](https://github.com/nautechsystems/nautilus_trader/tree/12982032fb970cabc085f00169c720792c3edecf/crates/adapters/binance): separate algo lookup, child identities, recovery. Architectural reference with substantial Rust/Python integration cost.
- [Hummingbot Binance perpetual](https://github.com/hummingbot/hummingbot/tree/9af100d6822da7d2d0291a906c730ef172284ee2/hummingbot/connector/derivative/binance_perpetual): tracked-order/trade reconciliation and tests. Check endpoint freshness before adapting examples.
- [CCXT Binance](https://github.com/ccxt/ccxt/blob/3eef3f52e3310f5a3b74eba8806d6d7f3ad43005/python/ccxt/binance.py): product dispatch and error normalization examples. Implementation claims are not Binance contract proof.
- [Hypothesis state machines](https://github.com/HypothesisWorks/hypothesis/blob/9ab0be61aaaa27396fc1bbf4b34e7925cc68d1e2/hypothesis/src/hypothesis/stateful.py): candidate for model-based order/recovery sequences when the implementation warrants it.

Inspect the license of the exact file/package before copying code. A repository's GitHub license label may be missing or may not describe every subpackage. Prefer learning an invariant over importing a whole trading framework into Agentrader.

## Local evidence

The checkout's `docs/research/crypto-bot-20261115` contains source contracts, workflow decisions, environment review, open questions and delivery reports. `reports/crypto-bot-research-20261115` contains snapshots, source hashes and measured outputs. Distinguish source extraction, local tests, public GET observations and authenticated exchange execution in every support claim.

For catalog research, consult the latest delivery links in the research README. The initial 555-route inventory and scripts/research/audit_product_surface.py, audit_extended_symbol_scenarios.py, audit_filter_boundaries.py and verify_broad_research.py describe dated snapshot checks. Select a check when its source and assertion match the research question.
