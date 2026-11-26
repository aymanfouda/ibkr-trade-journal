# Troubleshooting

| What you see | Cause | Fix |
|---|---|---|
| `sync` keeps logging `Cannot connect ... next try in 10 s` | TWS not running, API disabled or wrong port | start TWS, enable the API, check `connection.port`; `sync` connects by itself |
| `Client id 103 is already used by another API application` | two apps with one client id | change `connection.client_id` |
| `sync`: `0 execution(s) from IBKR` | no trades today, or a market holiday | normal; the API only returns recent executions, use a Flex file for history |
| `N commission(s) filled in` on a later sync | IBKR reports commissions shortly after executions | normal |
| `import-flex`: `no trade rows found` | the file has no Trades section, or is not CSV | check the query (see [flex-query.md](flex-query.md)) |
| `skipped ... level of detail ORDER` | the query is set to Order or Closed Lot detail | set level of detail to Execution |
| `skipped ... asset class OPT` | options in the file and `stocks_only = true` | expected; the journal is built for stocks |
| `skipped ... unreadable date/time` | an unusual date format | use `yyyyMMdd` or `yyyy-MM-dd` dates and `HHmmss` or `HH:mm:ss` times |
| Times off by some hours | `flex_time_zone` does not match the query | set the zone your Flex times are in |
| A trade appears as an open position | its closing execution is not in the journal yet | sync or import the missing period |
| `No journal database at ... yet` | nothing imported yet | run `sync`, `import-flex` or `demo` first |
| `--since must look like 2026-10-01` | wrong date format | use YYYY-MM-DD |
| Report charts empty when opened offline | plotly.js is loaded from its CDN by default | create the report with `--offline` |

TWS message codes are explained in IBKR's list:
https://www.interactivebrokers.com/campus/ibkr-api-page/tws-api-error-codes/
