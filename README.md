# IBKR Trade Journal

A trade journal for **US stock trades at Interactive Brokers**. It copies your executions into a
local SQLite database (from TWS / IB Gateway, or from an IBKR Flex Query file for older history),
groups them into round trips, and writes an HTML report: equity curve and drawdown, win rate,
profit factor, expectancy, results per symbol and per month, and every trade.

Python with [ib_async](https://github.com/ib-api-reloaded/ib_async), SQLite, Jinja2 and Plotly.
By [Ayman Fouda](https://aymanfouda.com).

![Report overview (demo data)](docs/screenshots/report_overview.png)

> **Disclaimer.** This project is for education. It is not financial or tax advice, and its
> figures are no substitute for your broker's official statements. Past results do not predict
> future results. You use it at your own risk. Full text: [DISCLAIMER.md](DISCLAIMER.md).

## Try it in 1 minute (no IBKR account needed)

```bash
git clone https://github.com/aymanfouda/ibkr-trade-journal.git
cd ibkr-trade-journal
pip install -r requirements.txt
python journal.py demo
```

This builds a demo journal from invented trades (labelled DEMO DATA) and writes
`reports/demo_report.html`. Open it in a browser.

## Commands

```bash
python journal.py sync                         # today's executions from TWS / IB Gateway (read-only)
python journal.py sync --every 15              # keep syncing every 15 minutes, Ctrl+C to stop
python journal.py import-flex trades.csv       # history from IBKR Flex Query CSV files
python journal.py report                       # reports/journal_report.html
python journal.py report --since 2026-10-01 --symbol AAPL --offline
python journal.py stats                        # the summary in the console
```

`--offline` embeds plotly.js in the report (about 4.5 MB more) so it opens without internet.

## What the report shows

- **Summary**: net P&L after commissions, win rate, profit factor, expectancy per trade, maximum
  drawdown (also in % when you set `starting_equity`), payoff ratio, average holding time,
  largest win and loss, streaks, gross profit and loss, commissions.
- **Equity curve and drawdown** of closed trades.
- **Net result of every trade**, **net P&L by month** and **by symbol**, with a per-symbol table.
- **The latest 50 trades**: entry and exit prices, quantity, net P&L, return, holding time.
- **Positions still open** at the end of the data.
- Light, dark and system themes.

| Trades and symbols | Dark theme |
|---|---|
| ![Trades](docs/screenshots/report_trades.png) | ![Dark theme](docs/screenshots/report_dark.png) |

## How executions become trades

A **round trip** starts when the position in a symbol leaves zero and ends when it is back at
zero, so scaling in and out with several executions still counts as one trade. An execution that
flips the position (selling 150 shares while long 100) closes the long trade and opens a short
one; its quantity and commission are split between the two. Because every trade ends flat, its
result is what the closing executions brought in minus what the opening executions cost (the
reverse for shorts), minus all commissions.

Example: buy 100 at 10.00 (commission 1.00), sell 150 at 11.00 (1.50), buy 50 at 10.50 (1.00):

| Trade | Quantity | Entry | Exit | Gross | Commission | Net |
|---|---|---|---|---|---|---|
| Long | 100 | 10.00 | 11.00 | +100.00 | 1.00 + 1.00 | +98.00 |
| Short | 50 | 11.00 | 10.50 | +25.00 | 0.50 + 1.00 | +23.50 |

## Where the data comes from

| Source | Range | How |
|---|---|---|
| TWS / IB Gateway API | today (TWS can keep up to 7 days) | `journal.py sync` after the close, or `sync --every 15` during the day |
| Flex Query CSV | any date range | IBKR Client Portal, see below |

Both use IBKR's execution id, so syncing every day and importing a Flex file for the same days
never creates duplicates. Commissions that arrive after an execution are filled in by the next
sync. Options, futures and other asset classes are skipped (`stocks_only = true`).

### Flex Query setup (once)

In IBKR Client Portal: **Performance & Reports > Flex Queries > Activity Flex Query > Create**.

- Section **Trades**, level of detail **Execution**.
- Fields: Symbol, Quantity, TradePrice, DateTime, IBExecID, Buy/Sell, IBCommission,
  IBCommissionCurrency, CurrencyPrimary, AssetClass, Conid, ClientAccountID (Exchange and
  OrderReference are used when present).
- Format **CSV**. Both the plain table and the layout with header and trailer records are read.

[docs/flex_trades_example.csv](docs/flex_trades_example.csv) shows the expected columns. Set
`flex_time_zone` to the time zone of your Flex times (default `America/New_York`).

## Requirements

- Python 3.11 or newer
- For `sync`: TWS or IB Gateway with the API enabled. The connection is always read-only, so you
  can tick **Read-Only API** in TWS. It waits for TWS like the bot does (2 s, 5 s, 10 s, then
  every 10 s) instead of failing when TWS is not running yet.

```bash
pip install -r requirements.txt
cp config.example.toml config.toml        # Windows: copy config.example.toml config.toml
```

| Setting | Default | Meaning |
|---|---|---|
| `connection.port` | 7497 | 7497 TWS paper, 7496 TWS live, 4002 / 4001 IB Gateway |
| `connection.client_id` | 103 | unique per API application |
| `journal.database` | `data/journal.sqlite` | your journal (the demo uses its own file) |
| `journal.starting_equity` | 0 | set it to also see drawdown in % |
| `journal.flex_time_zone` | `America/New_York` | time zone of Flex DateTime values |

## Database

One SQLite table, `executions`, keyed by IBKR's execution id (side, quantity, price, commission,
time in UTC, exchange, order reference, source `api` / `flex` / `demo`). Open it with any SQLite
tool, for example:

```sql
SELECT symbol, COUNT(*) AS executions, SUM(commission) AS commissions
FROM executions GROUP BY symbol ORDER BY executions DESC;
```

## Project layout

```
journal.py                  command line: sync, import-flex, report, stats, demo
tradejournal/
  ibkr_sync.py              executions from TWS / IB Gateway (read-only)
  flex_import.py            Flex Query CSV reader (both layouts)
  db.py                     SQLite storage, duplicate-safe
  roundtrips.py             executions -> round trips, including position flips
  metrics.py                win rate, profit factor, expectancy, drawdown, streaks
  report.py                 Plotly charts and the HTML report
  templates/report.html.j2  report layout with light / dark theme
  demo.py                   invented, seeded demo trades
  connection.py, config.py, log_setup.py, paths.py
```

## How it was tested

- `sync` against a TWS paper account (connect, read-only request, store, clean disconnect).
- `import-flex` with both CSV layouts, a second section that is not trades, ORDER-level rows,
  option rows, a cancelled trade and a re-import of the same file (0 duplicates).
- Round trips with scaling in and out and a position flip, checked by hand (table above).
- The demo report's net P&L and commissions checked against an independent cash-flow sum.
- The report opened in a real browser in both themes, with `--since`, `--symbol` and `--offline`.

## Documentation

| Guide | Contents |
|---|---|
| [Setup](docs/setup.md) | install, demo, sync from TWS, import, reports, back-up |
| [Configuration](docs/configuration.md) | every setting with type, default and meaning |
| [Flex Query import](docs/flex-query.md) | creating the query in Client Portal, fields, time zone |
| [How the numbers are computed](docs/metrics.md) | round trips, every statistic with its definition, a worked example |
| [Database](docs/database.md) | table columns and example SQL queries |
| [Troubleshooting](docs/troubleshooting.md) | sync, import and report messages |
| [Disclaimer](DISCLAIMER.md) | full disclaimer |

## Related projects

- [ibkr-stock-bot-template](https://github.com/aymanfouda/ibkr-stock-bot-template): a stock trading bot for IBKR
- [ibkr-stock-dashboard](https://github.com/aymanfouda/ibkr-stock-dashboard): read-only web dashboard for the account and the bot
- [ib-data-downloader](https://github.com/aymanfouda/ib-data-downloader): historical bars from IBKR into CSV

## Disclaimer

This software is provided for educational purposes only. It is not investment, financial,
legal or tax advice. Its figures are computed from the data you import and may differ from your
broker's official statements, which remain the reference for taxes and accounting. Past
results do not predict future results. Trading involves substantial risk of loss. The software
is provided "as is", without warranty of any kind, and the author accepts no liability for any
loss or damage arising from its use.

Interactive Brokers, IBKR, TWS and IB Gateway are trademarks of Interactive Brokers LLC. This
project is not affiliated with, endorsed by or sponsored by Interactive Brokers.

The full disclaimer is in [DISCLAIMER.md](DISCLAIMER.md).

## License

[MIT](LICENSE)

## About

Built by **Ayman Fouda**, trading automation developer: Python trading bots, dashboards and
backtests for Interactive Brokers and other brokers.

- Website: [aymanfouda.com](https://aymanfouda.com)
- Fiverr: [fiverr.com/ayman_fouda](https://www.fiverr.com/ayman_fouda)
