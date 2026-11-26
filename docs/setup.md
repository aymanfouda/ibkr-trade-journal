# Setup

Read the [disclaimer](../DISCLAIMER.md) first.

## 1. Install

Python 3.11 or newer.

```bash
git clone https://github.com/aymanfouda/ibkr-trade-journal.git
cd ibkr-trade-journal
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## 2. See it with demo data

```bash
python journal.py demo
```

Builds `data/demo_journal.sqlite` from invented, seeded trades and writes
`reports/demo_report.html`. The demo database is rebuilt on every run and never mixes with your
own journal. Use `--demo` with `report` and `stats` to look at it again.

## 3. Your own trades

```bash
cp config.example.toml config.toml        # Windows: copy config.example.toml config.toml
```

Two ways to fill the journal; you can use both, duplicates are skipped.

**From TWS / IB Gateway** (today's executions):

```bash
python journal.py sync
```

TWS must run with the API enabled (File > Global Configuration > API > Settings > Enable ActiveX
and Socket Clients). The journal only reads, so **Read-Only API** may be ticked. If TWS is not
running yet, `sync` waits for it (2 s, 5 s, 10 s, then every 10 s). Run it once a day after the
close, or keep it running during the day:

```bash
python journal.py sync --every 15
```

**From an IBKR Flex Query file** (any period): see [flex-query.md](flex-query.md).

```bash
python journal.py import-flex 2026_trades.csv
```

## 4. Report

```bash
python journal.py report                              # reports/journal_report.html
python journal.py report --since 2026-10-01           # trades closed on or after that date
python journal.py report --symbol AAPL --out aapl.html
python journal.py report --offline                    # plotly.js embedded, opens without internet
python journal.py stats                               # summary in the console only
```

Set `journal.starting_equity` in the config to also see the maximum drawdown in percent.

## 5. Back up

Your journal is one file, `data/journal.sqlite`. Copy it to back it up. Everything else (reports,
demo data) can be rebuilt.
