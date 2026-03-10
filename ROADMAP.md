# Roadmap

Updated: 2026-03-10

## Near term

- Simplify the main dashboard so each panel answers one question only.
  - Keep the flow-neutralized cumulative return chart.
  - Remove redundant panels that restate the same story with a different visual.
- Clarify the account summary semantics.
  - Distinguish `book snapshot date` from `live valuation timestamp`.
  - Stop implying that the account value is stale just because the last inventory snapshot is older than today.

## Today Focus

- Make the baseline explicit in the UI.
  - Default reference should remain the previous US cash close, not midnight.
  - Add a short explanation in-product for why this is the right daily comparison anchor for US equities.
- Add a historical session mode.
  - Allow replaying `Today Focus` for any chosen trading day, not only the current day.
  - Keep the same decomposition: local move first, then FX translation, then EUR total.
- Improve timeline clarity.
  - Keep pre-market, cash open, and cash close markers.
  - Add clearer timezone wording so Paris and New York are unambiguous.

## Account Value Freshness

- Rework the account value card so it reflects the latest usable state:
  - latest known positions from the most recent IBKR inventory snapshot
  - latest known cash balances
  - latest available market prices for valuation
- Surface three timestamps separately:
  - positions snapshot timestamp
  - cash snapshot timestamp
  - live market valuation timestamp
- Investigate whether the current `summary.as_of` is tied to the last positions snapshot (`2026-03-06` in the current data) rather than the latest valuation pass.

## Performance

- Reduce dashboard latency.
  - Audit frontend overfetching and stop loading data that is not rendered.
  - Cache expensive live valuation and FX computations where safe.
  - Consider splitting heavy charts behind deferred loading.
- Measure end-to-end timings on the Mac mini live setup.
  - API response times
  - frontend render cost
  - chart payload sizes

## Design

- Rework the hero area.
  - Less border-heavy cards
  - Cleaner title and subtitle hierarchy
  - Better handling of the selected window summary
- Revisit the visual density of dashboard cards.
  - Reduce the "outlined box" feel
  - Make the main story more obvious before secondary detail

## Data Model

- Keep the current historical IBKR position snapshots as the source of truth for historical holdings.
- Preserve the separation between:
  - IBKR-imported history
  - manual/demo data
  - derived current positions
  - live valuation outputs
- Add a daily integrity check so the previous day's share counts are easy to verify account by account.
