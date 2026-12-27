# PIC_5 — Return >5% + RSI(9) 30–40

## Purpose

PIC_5 is the forward-testing stock-selection strategy used by the existing orchestrator to produce the final daily recommendation set. It translates the approved Research Cockpit hypothesis into a repeatable daily signal-generation workflow.

The strategy tests a narrow momentum-continuation hypothesis:

> Among stocks in the current Nifty 500 snapshot, a stock with a one-session return greater than 5% and an RSI(9) between 30 and 40 may be worth monitoring for subsequent price behaviour.

This is a research hypothesis, not evidence of profitability or a recommendation to buy a security.

## Entry conditions

All three conditions must be true on the latest available completed Bhavcopy session:

| Feature | Rule | Boundary |
|---|---|---|
| One-session return | `RETURN_1 > 5` | Strictly greater than 5% |
| RSI(9) lower bound | `RSI_9 >= 30` | Inclusive |
| RSI(9) upper bound | `RSI_9 <= 40` | Inclusive |

The conditions are combined with AND logic. A stock that satisfies the return condition but falls outside the RSI range is not selected. A stock inside the RSI range but with a one-session return of 5% or less is also not selected.

The feature definitions and condition expressions are declared in `strategies/pic_5_rsi_30_40/strategy.py`. Feature calculation is delegated to the shared Research Engine rather than implemented separately in PIC_5.

## Universe and membership assumptions

PIC_5 uses:

- Universe type: `major_stocks`.
- Membership basis: `current_snapshot`.
- Source file: `raw/nifty_500_universe.csv` in the private `STOCK_SCANNER_DATA` repository.

This is the current Nifty 500 constituent snapshot. It is not a point-in-time historical Nifty 500 membership series. When the strategy is evaluated over older data, applying today's constituent list can exclude companies that were constituents in the past and can introduce survivorship or membership bias. The strategy must not be described as using historical point-in-time Nifty 500 membership.

For reproducibility within a run, PIC_5 obtains the data repository revision first and loads the Bhavcopy history and Nifty 500 universe CSV using that same Git revision. The revision is included in each signal-audit/recommendation row and in the returned run metadata.

## Data and signal calculation

The strategy uses `ResearchDataRepository` to access archived NSE daily Bhavcopy data.

1. It obtains the data repository's current Git revision.
2. It identifies the latest archived Bhavcopy session on or before the requested recommendation date. This becomes the signal date.
3. It loads the history window ending on that signal date, starting 120 calendar days earlier. This provides the warm-up history for the research features; it is not a 120-trading-session window.
4. It normalises the symbol, date and close fields, then applies the current Nifty 500 snapshot.
5. It calculates `RETURN_1` and `RSI_9` using `research.engine.feature_engine.calculate_features`.
6. It applies the entry conditions using `research.engine.temporal_evaluation.generate_signal_mask`.
7. It retains only qualified signals from the latest available signal date.

RSI is calculated through the shared indicator implementation (`indicators.rsi_engine.calculate_rsi_series`) using Wilder-style exponential smoothing. PIC_5 therefore uses the Research Engine's feature definitions and condition evaluator, helping keep the forward-testing strategy aligned with the Research Cockpit hypothesis.

### Signal date versus recommendation date

These dates represent different things:

- **Signal date:** latest available completed Bhavcopy session used to calculate the conditions.
- **Recommendation date:** date on which the strategy run is requested, defaulting to the current date in the Asia/Kolkata timezone.

They can differ on weekends, exchange holidays, before a new Bhavcopy file is available, or when the strategy is run before the latest session has been ingested.

The `signal_close_price` field is the daily NSE Bhavcopy `CLOSE` used for the research signal. It is not the entry fill used by the downstream recommendation return calculator.

## Entry-price snapshot

After identifying qualified signals, PIC_5 attempts to retrieve a same-recommendation-date one-minute close snapshot for each candidate from Yahoo Finance using `yfinance`:

- Interval: `1m`.
- Request period: `1d`.
- NSE ticker suffix: `.NS`.
- A quote is accepted only when its bar date, converted to Asia/Kolkata, matches the recommendation date.
- The exact returned close, bar timestamp, retrieval timestamp and source are recorded. The price is not rounded by PIC_5.

The Yahoo Finance snapshot is an informational market-data value. It is not a broker LTP, an order-book quote, or a guaranteed executable fill. It may be unavailable, delayed, incomplete or unsuitable for execution.

A missing same-day quote does not erase a qualified research signal:

- The signal remains in the signal-audit output with an unavailable entry price.
- It is excluded from the `recommendations` DataFrame because the existing downstream return-analysis flow requires a valid positive entry price.

This separation preserves the distinction between a rule-qualified research signal and a row that can be processed by the existing recommendation-analysis pipeline.

## Output files

PIC_5 writes to the `strategies/pic_5_rsi_30_40/` directory under the configured `STOCK_SCANNER_DATA` repository.

| File | Contents |
|---|---|
| `pic_5_rsi_30_40_YYYY-MM-DD.csv` | Qualified signals with a valid positive same-day entry-price snapshot. This is the recommendation file passed downstream. |
| `pic_5_rsi_30_40_signals_YYYY-MM-DD.csv` | Every qualified signal, including signals without an accepted same-day quote. This is the audit file. |

Both files are written with the defined output headers even when there are no qualifying rows. This prevents a previous same-day file from being mistaken for the current run's output.

The row-level output includes:

- Recommendation date and strategy name.
- Stock symbol.
- One-session return percentage and RSI(9).
- Signal date and Bhavcopy signal close.
- Optional entry close, quote-bar timestamp, retrieval timestamp and quote source.
- Universe type and membership basis.
- Data repository revision.

The returned Python result also includes `signal_candidates`, `recommendations` and run metadata such as the signal date, history range, data revision, signal count, recommendation count and number of unquoted signals.

## Orchestrator integration

Run the full daily workflow from the application repository root:

```bash
python orchestrator_main.py
```

The orchestrator runs Strategy 1, Strategy 2 and PIC_5. Their individual outputs are retained. The selector explicitly looks for the result whose strategy name is `PIC_5 - RSI_30_40` and uses its `recommendations` DataFrame for the final recommendation file.

The final file is written under the configured `STOCK_SCANNER_DATA/final_recommendations/` directory as:

```text
final_recommendations_YYYY-MM-DD.csv
```

The selector's choice is an explicit workflow rule. It is not a statistical comparison that independently proves PIC_5 is superior to Strategy 1 or Strategy 2.

PIC_5 only generates signals and recommendation rows. Subsequent return calculations, managed-exit analysis, reporting and email delivery are handled by separate downstream modules.

## Testing

Run the strategy-specific tests from the application repository root:

```bash
python -m pytest tests/test_pic_5_rsi_30_40_strategy.py -v
```

The dedicated tests cover:

- The strategy name and fixed research-hypothesis parameters.
- Application of the return and RSI entry conditions to synthetic price history.
- Writing an empty CSV with the expected output columns.

These tests do not validate Yahoo Finance availability, completeness of the private Bhavcopy archive, live order execution, or the profitability of the hypothesis. Run the repository's broader regression suite after changes that affect shared feature calculation, the data repository, orchestration or downstream analysis:

```bash
python -m pytest -q
```

## Limitations and interpretation

1. **Current-universe bias:** the current Nifty 500 snapshot is applied to the entire loaded history. This is not point-in-time index membership.
2. **Historical-data dependency:** the result depends on the coverage and correctness of the private Bhavcopy archive and the constituent snapshot at the pinned data revision.
3. **Close-based signal:** the entry conditions use completed daily Bhavcopy close data. The signal is only known after that session's close and data availability.
4. **Separate entry snapshot:** the optional Yahoo Finance one-minute close is a data snapshot, not a simulated order fill or an executable broker quote.
5. **Quote availability filtering:** a qualifying signal without a valid same-day quote is kept in the audit file but omitted from the recommendation file.
6. **No portfolio simulation in this module:** PIC_5 does not itself model capital allocation, position sizing, concurrent positions, liquidity, partial fills or portfolio drawdown.
7. **No profitability claim:** a rule match is not evidence of a persistent statistical edge. Evaluation must account for validation, costs, benchmark-relative performance, sample size, repeated hypothesis selection and changing market conditions.

PIC_5 is an experimental research and forward-testing component of Stock Scanner. It should not be used as a standalone instruction to place live trades.
