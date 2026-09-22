# Shared market-feature verification

Prepared on 22 September 2026; the market cutoff is 14 September 2026 00:00 UTC (completed minute ending then).

- 128 definitions: 120 asset measurements plus eight shared BTC/ETH relationships. Each symbol maps to 128 ordered numeric slots; a compact two-symbol observation contains 248 distinct values.
- Native output: 13 Parquets, 411,393,709 bytes, 7,498,442 cadence rows. Candle history begins 8 September 2019 for BTCUSDT and 27 November 2019 for ETHUSDT. This is Binance USD-M perpetual trade-price history.
- Earlier history added: 1,879,097 minute candles and 3,910 funding settlements. All 1,086 pre-existing files/manifest entries were preserved. There is one unavailable BTC minute at 2019-09-08 19:00 UTC; it remains an explicit gap. Early funding intervals/mark prices not supplied by the source remain unavailable.
- All 128 inputs per symbol are available at the three frozen evaluation starts: 2021-09-13, 2021-10-20 and 2023-08-01. Earlier source dates still contain honest warm-up nulls. Existing official daily/monthly Binance candle disagreements remain documented; canonical prices were not silently changed.
- Future-extension check: all 24,465,851 earlier feature cells remain exactly equal when extending the cutoff from 2023-08-02 to 2026-09-14.
- 194 feature/prehistory/consumer/accounting checks passed. A complete deterministic fixture replay checked 158 saved consumer/tool observations (40,448 numeric slots), with accounting identical to the previous shared-feature fixture: 6,021 account rows, 124 journal rows, 106 fills and 38 reviews.
- One later live model review used two Responses requests and completed an ETH reduction. 78 transport/runtime checks passed. This verifies a bounded integration path, not full experiment completion or decision quality.

Immutable prepared-store manifest SHA-256:
`937b6526bc0d848c3d3d9acc94b045a3c162023156396a7c0a72e9da4a67cf27`

Canonical source-manifest SHA-256:
`c360ee4a463f9fa72ddc7f02ebb91a66130b7092411f7f4f0a73177e680d95e7`

Detailed local evidence is preserved under the workspace's `outputs/market-128/` and `outputs/live-codex-check/`: reports, machine-readable verifications, source snapshots, test logs and original consumer examples. These reports are separate from the dataset and are not needed to read the Parquets. Historical archive publication latency and predictive usefulness remain unverified. No spot history, synthetic padding or future prices fill unavailable features.

## Portable delivery checks

The full minute-aligned export contains 3,689,643 BTC rows and 3,575,055 ETH rows. Each has 128 numeric features plus its observation timestamp, with missingness in matching companion Parquets. The four Parquets total 463,389,088 bytes. Export took 34.75 seconds with 1.12 GB peak RAM. Seven export tests passed; 32 observed rows (4,096 values and matching missingness reasons) across source origins, the three evaluation starts and funding/calendar boundaries exactly match the native observation reader. This is a bounded numerical comparison, not a second exhaustive recalculation of every feature.

The proposed Git source was checked in a fresh directory: **900 tests discovered, 895 passed, five optional installed-evidence checks skipped**. A separate run with the installed evidence exercised all 893 earlier GMX cases, including the opt-in real-source rebuild. The seven export checks are additional. No model calls or acquisitions were needed. The legacy S3 suite was not run successfully because its separate `lz4` dependency was not installed; it is unrelated to feature reading/export.
