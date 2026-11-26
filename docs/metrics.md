# How the numbers are computed

All money figures are **net of commissions** and in the stocks' currency (the journal does not
convert currencies; keep one currency per journal for meaningful totals).

## From executions to round trips

Executions are grouped per symbol and processed in time order (ties by execution id).

- A **round trip** starts when the position leaves 0 and ends when it returns to 0.
- An execution in the direction of the position **opens** (adds); one against it **closes**.
- An execution larger than the open position **flips** it: the part up to 0 closes the current
  trade, the rest opens a new trade in the other direction. Its commission is split in
  proportion to the shares in each part.
- Executions left at the end without returning to 0 are reported as **positions still open** and
  are not part of any statistic.

Per round trip:

| Field | Definition |
|---|---|
| direction | LONG if the first execution bought, SHORT if it sold |
| quantity | the largest absolute position held during the trade |
| entry price | volume-weighted average price of the opening executions |
| exit price | volume-weighted average price of the closing executions |
| gross P&L | LONG: closing value - opening value; SHORT: opening value - closing value |
| commission | all commissions of the trade's executions (split ones pro rata) |
| net P&L | gross P&L - commission |
| return | net P&L / (entry price x quantity), in % |
| held | exit time of the last execution - time of the first execution |

Because a trade always ends flat, its result is the same whether lots are matched FIFO, LIFO or
by average cost.

## Statistics

`n` = number of closed round trips. A trade with net P&L exactly 0 counts as neither a win nor a
loss.

| Statistic | Definition |
|---|---|
| Net P&L | sum of net P&L |
| Win rate | winning trades / n |
| Gross profit | sum of net P&L of winning trades |
| Gross loss | sum of net P&L of losing trades (negative) |
| Profit factor | gross profit / absolute gross loss; empty when there is no losing trade |
| Expectancy | net P&L / n (average result per trade) |
| Average win / loss | gross profit / wins, gross loss / losses |
| Payoff ratio | average win / absolute average loss |
| Max drawdown | largest drop of the cumulative net P&L (in exit order) below its running peak; the peak starts at 0 |
| Max drawdown % | with `starting_equity` > 0: the same drop as a % of `starting_equity + peak` |
| Largest win / loss | best and worst single trade |
| Longest win / loss streak | most consecutive winning / losing trades in exit order |
| Average holding | mean of "held" over all trades |
| Monthly P&L | net P&L grouped by the UTC month of the exit |

The drawdown uses closed trades only, so it does not see moves while a position is open.

## Filters

- `--symbol X` uses only that symbol's executions.
- `--since YYYY-MM-DD` keeps trades **closed** on or after that date (UTC). Trades are matched on
  the full history first, so a trade opened before the date and closed after it stays complete.

## Worked example

Buy 100 at 10.00 (commission 1.00), sell 150 at 11.00 (1.50), buy 50 at 10.50 (1.00):

| Trade | Quantity | Entry | Exit | Gross | Commission | Net |
|---|---|---|---|---|---|---|
| Long | 100 | 10.00 | 11.00 | +100.00 | 1.00 + 1.00 (100/150 of 1.50) | +98.00 |
| Short | 50 | 11.00 | 10.50 | +25.00 | 0.50 (50/150 of 1.50) + 1.00 | +23.50 |

Net P&L 121.50, win rate 100 %, profit factor empty (no losses).
