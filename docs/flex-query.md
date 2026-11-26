# Importing history with an IBKR Flex Query

The TWS API only returns recent executions (today, or up to 7 days when TWS keeps them). For
older history, export a Flex Query from IBKR Client Portal and import it.

## Create the query (once)

1. Client Portal > **Performance & Reports > Flex Queries**.
2. **Activity Flex Query > Create** (the + icon).
3. Sections: tick **Trades**. In its options choose level of detail **Execution** (other
   levels are summaries and are skipped on import).
4. Fields (at least):

   | Field | Used for |
   |---|---|
   | Symbol | symbol |
   | Quantity | quantity (negative for sells) |
   | TradePrice | price |
   | DateTime (or TradeDate + TradeTime) | execution time |
   | IBExecID | duplicate detection, the same id the API uses (TradeID is a fallback) |
   | Buy/Sell | side; cancelled trades marked "(Ca.)" are skipped |
   | IBCommission, IBCommissionCurrency | commission (stored as a positive cost) |
   | AssetClass | `STK` rows only while `stocks_only = true` |
   | CurrencyPrimary, Conid, ClientAccountID, Exchange, OrderReference, LevelOfDetail | stored when present |

5. Delivery configuration: format **CSV**, include column headers. With or without "include
   header and trailer records": both layouts are read.
6. Date format `yyyyMMdd` or `yyyy-MM-dd` (or `MM/dd/yyyy`), time format `HHmmss` or
   `HH:mm:ss`, any separator.
7. Save, then **Run** it for the period you want (up to 365 days per run) and download the CSV.

## Import

```bash
python journal.py import-flex 2025_trades.csv 2026_trades.csv
```

The output lists, per file, the trade rows read, new executions, commissions filled in, rows
already known, and every skipped row with its reason:

```
2026_trades.csv: 412 trade row(s), 398 new execution(s), 0 commission(s) filled in, 6 already known
  skipped 5 row(s): asset class OPT
  skipped 3 row(s): cancelled trade
```

Importing the same file twice adds nothing. A file that also holds other sections (cash
transactions, positions) is fine: only rows under a header with trade columns are read.

## Time zone

Flex times carry no time zone in the file. Set `journal.flex_time_zone` to the zone your query
reports in (default `America/New_York`). To check it, compare the time of one known execution
in the file with the time TWS shows for it. Times are stored in UTC, the same as executions from
the API, so API and Flex executions of the same trade line up.

## Example

[flex_trades_example.csv](flex_trades_example.csv) is a small file in the expected format
(account number replaced by `U0000000`).
