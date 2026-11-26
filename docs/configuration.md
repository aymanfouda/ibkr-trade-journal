# Configuration reference

`config.toml` (or the file given with `--config`). Relative paths start at the project folder.
Unknown keys, wrong types and out-of-range values are refused with one message per problem
(exit code 2). `journal.py demo` and `--demo` work without a config file.

## [connection]

Used by `sync` only. The connection is always read-only; there is no `readonly` key.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `host` | string | `"127.0.0.1"` | computer running TWS / IB Gateway |
| `port` | integer | `7497` | 7497 TWS paper, 7496 TWS live, 4002 Gateway paper, 4001 Gateway live |
| `client_id` | integer | `103` | unique among the API applications on the same TWS |
| `account` | string | `""` | account to read; empty uses the only account of the login |
| `connect_timeout_sec` | number | `10` | how long one connection attempt may take |
| `reconnect_backoff_sec` | list of numbers | `[2, 5, 10]` | waits between attempts; the last value repeats forever |
| `heartbeat_sec` | number | `30` | TWS must answer a time request this often during `sync --every` (minimum 5) |

## [journal]

| Key | Type | Default | Meaning |
|---|---|---|---|
| `database` | string | `"data/journal.sqlite"` | your journal |
| `demo_database` | string | `"data/demo_journal.sqlite"` | used by `demo` and `--demo`; must differ from `database` |
| `report_folder` | string | `"reports"` | where reports go unless `--out` is given |
| `starting_equity` | number | `0` | 0 = off; a positive value adds the drawdown in % of equity |
| `flex_time_zone` | string | `"America/New_York"` | time zone of the DateTime values in your Flex files (IANA name) |
| `stocks_only` | bool | `true` | skip options, futures, forex and other asset classes |

## [logging]

| Key | Type | Default | Meaning |
|---|---|---|---|
| `level` | string | `"INFO"` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `folder` | string | `"logs"` | where log files go |
| `max_file_mb` | number | `10` | a run's log file is rotated at this size |
| `backup_count` | integer | `5` | rotated files kept per run |
| `keep_days` | integer | `14` | at start-up, delete log files older than this |
| `max_total_mb` | number | `200` | then delete the oldest files until the folder is below this size |
