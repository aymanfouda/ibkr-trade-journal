# Database

The journal is one SQLite file (`data/journal.sqlite` by default). Open it with any SQLite tool
(DB Browser for SQLite, the `sqlite3` command, pandas) to run your own queries.

## Table `executions`

One row per execution, keyed by IBKR's execution id. The same id appears in the TWS API and in
Flex Query files, so the same execution is never stored twice.

| Column | Type | Notes |
|---|---|---|
| `exec_id` | TEXT, primary key | IBKR execution id; `flex-trade:<TradeID>` when a Flex file has no IBExecID |
| `account` | TEXT | account id as reported |
| `symbol` | TEXT | upper case |
| `con_id` | INTEGER | IBKR contract id, when known |
| `sec_type` | TEXT | `STK` for stocks |
| `currency` | TEXT | contract currency |
| `side` | TEXT | `BUY` or `SELL` |
| `quantity` | REAL | shares, always positive |
| `price` | REAL | execution price |
| `commission` | REAL | positive cost; NULL until IBKR reports it, filled in by a later sync |
| `commission_currency` | TEXT | |
| `exec_time` | TEXT | ISO 8601 in UTC, for example `2026-11-25T19:36:12+00:00` |
| `exchange` | TEXT | venue |
| `order_ref` | TEXT | order reference, for example `stockbot:AAPL` for orders of the bot template |
| `perm_id` | INTEGER | IBKR permanent order id (API only) |
| `source` | TEXT | `api`, `flex` or `demo` |
| `imported_at` | TEXT | when the row was stored (UTC) |

CHECK constraints reject a side other than BUY / SELL, a quantity of 0 or less and a negative
price, so bad data raises an error instead of being stored or skipped silently.

Table `meta` holds `schema_version` (1).

## Example queries

Commissions and executions per symbol:

```sql
SELECT symbol, COUNT(*) AS executions, ROUND(SUM(commission), 2) AS commissions
FROM executions GROUP BY symbol ORDER BY executions DESC;
```

Executions of the bot template only:

```sql
SELECT exec_time, symbol, side, quantity, price
FROM executions WHERE order_ref LIKE 'stockbot:%' ORDER BY exec_time;
```

Executions still waiting for their commission:

```sql
SELECT exec_id, symbol, exec_time FROM executions WHERE commission IS NULL;
```
