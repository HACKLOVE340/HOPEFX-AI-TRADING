# NautilusTrader — research item 04

**Inspection date:** 2026-10-17\
**Reference:** [NautilusTrader GitHub repository](https://github.com/nautechsystems/nautilus_trader)

## Relevance to HOPEFX AI Hub

NautilusTrader is a trading-system engine rather than an AI image, animation, 3D-model, or interface-rendering library. It provides a Rust-native event-driven core, a Python control plane and interfaces for historical backtesting, real-time simulation and live execution. Its strategy API, normalized market/order domain model, venue adapters and backtest-analysis charts may be relevant as backend infrastructure if HOPEFX needs strategy simulation or execution. The project explicitly describes AI training workloads (for example reinforcement learning and evolutionary strategies), but this does not make the engine a generative-AI or visual-generation tool. [1] [2]

## Interaction pattern and representative API

The system is operated through Python or Rust code, configuration, command-line tooling and venue/data adapters; the primary product interaction is programmatic, not a user-facing visual editor. The repository's `examples/backtest/liquidation_demo.py` defines a `Strategy` subclass, subscribes to quotes in `on_start`, reacts in `on_quote`, creates a market order through `order_factory.market(...)`, adds synthetic `QuoteTick` data to `BacktestEngine`, then calls `engine.run()`. This is a concrete source example of event-driven strategy interaction and deterministic simulation, not evidence of a browser app or a live trading demo. [3]

Backtest analysis has a separate interactive visualization path: after a backtest, `create_tearsheet(engine=engine, output_path="backtest_results.html")` produces a report. `TearsheetConfig` selects charts and themes, and the docs enumerate equity, drawdown, returns, histogram and candlestick-with-fill charts. This is post-run analysis/reporting, distinct from strategy generation, editing, or order execution. [4]

## Rendering classification and verified method

- **Static image:** supported for analytical reports. The visualization docs say a static-image extension such as `.png` or `.pdf` exports through Kaleido; implementation also recognizes `.jpg`, `.jpeg`, `.webp` and `.svg`. This is chart/report raster or vector output, not generated artwork. [4] [5]
- **Articulated 2D/2.5D:** not found or verified. Plotly plots in a report are data visualizations; no skeletal animation, character rig, or 2.5D scene capability was found in the inspected source/docs.
- **Rigged 3D:** not found or verified. No 3D asset rigging, scene renderer, or 3D character pipeline is evidenced in the inspected scope.
- **Interactive analytical charts:** verified separately from static output. Official docs describe self-contained interactive HTML tearsheets using Plotly. Repository implementation imports Plotly and calls `fig.write_html(output_path)` for HTML output; static export is delegated to Kaleido. [4] [5]

No working executable demo was run in this inspection. The repository source example is a documented runnable backtest script, but runtime behavior was not independently executed here. No visual/browser accessibility audit was conducted.

## Evidence level

**Docs + source.** Official documentation verifies the engine's intended role, API examples, chart types, export formats and dependency extra. Primary repository code was inspected for the liquidation backtest example and the tearsheet implementation, including the Plotly HTML writer. The source repository landing page was also inspected. No runtime execution or UI demo inspection was completed. [1] [2] [3] [4] [5]

## Recommendation: adapt, narrowly

**Adapt as a backend/integration reference only** if HOPEFX needs event-driven strategy backtesting, a Python-facing trading API, or an analytical report generated from strategy results. The interactive tearsheet pattern could inform a report workflow, but the package is not itself a HOPEFX chart-widget drop-in or visual asset source. Keep its trading simulation/execution responsibilities separate from any AI generation or image/animation pipeline. Do not adopt it for static image creation, articulated 2D/2.5D, or rigged 3D; those capabilities were not evidenced. A live-trading deployment would require separate strategy, venue, credentials, risk and operational decisions, not merely integration of its chart component. [1] [2] [4]

## Licence and attribution

The repository states that its source is available under **GNU Lesser General Public License v3.0 (LGPL-3.0)**. The primary `LICENSE` file begins “GNU LESSER GENERAL PUBLIC LICENSE Version 3, 29 June 2007”; it contains LGPLv3's terms, including conditions for conveying modified versions and combined works. The repository README identifies **© 2015–2026 Nautech Systems Pty Ltd. All rights reserved.** If code is reused or redistributed, preserve applicable notices and comply with the complete LGPL-3.0 terms, including obligations that may apply to modified/combined library distributions; obtain legal review for the intended packaging/distribution. Attribution to include: **NautilusTrader, © 2015–2026 Nautech Systems Pty Ltd; licensed under GNU LGPL v3.0**, with a link to the repository and licence. [1] [6]

## Mobile, accessibility and performance

The docs say tearsheets are self-contained HTML viewable in modern browsers and describe Plotly charts. The inspected sources do **not** establish a mobile-specific layout guarantee, formal accessibility conformance, keyboard/screen-reader behavior, or measured chart performance; these remain unverified and should be tested with HOPEFX's actual devices, data volumes and assistive-technology requirements. The engine's performance claims are Rust core/asynchronous networking and nanosecond-resolution simulation support, not evidence of mobile rendering performance. HTML reports will require browser-side chart rendering; static Kaleido export has a separate dependency. [1] [2] [4]

## Integration cost and limitations

This is a substantial Python/Rust trading-engine dependency, not a lightweight front-end component. Integration entails compatible Python/package versions, strategy and domain-model mapping, market-data ingestion, and possibly venue adapter configuration, credentials, operational monitoring and explicit risk controls. The visualization extra adds Pandas, Plotly and Kaleido; installation docs recommend a virtual environment and `uv`, and distinguish v2 release-candidate wheels from stable v1, whose API differs from v2 docs. The repository currently documents Python versions and OS targets on its landing page; confirm the exact release/package matrix before pinning. Venue feature support varies by adapter. Backtest/live parity reduces divergence but does not eliminate differences in venue, transport, timing, persistence, external activity or reconciliation. [1] [2] [4]

## References

[1]: https://github.com/nautechsystems/nautilus_trader "NautilusTrader repository README"\
[2]: https://nautilustrader.io/docs/latest/concepts/overview/ "NautilusTrader overview documentation"\
[3]: https://github.com/nautechsystems/nautilus_trader/blob/develop/examples/backtest/liquidation_demo.py "Repository liquidation backtest example"\
[4]: https://nautilustrader.io/docs/latest/concepts/visualization/ "Visualization documentation"\
[5]: https://github.com/nautechsystems/nautilus_trader/blob/develop/python/nautilus_trader/analysis/tearsheet.py "Tearsheet implementation"\
[6]: https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE "Repository LGPL-3.0 licence file"
