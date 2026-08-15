# rpclat-probe

JSON-RPC latency probe for Ethereum-style nodes. It sends `eth_blockNumber`
to each endpoint, records timing and block height in sqlite, and reports
which node is slow or behind.

Source: https://github.com/jebony/rpclat-probe

## What it does

- Reads one endpoint per line from a text file.
- Accepts either `url` or `label url`.
- Samples `eth_blockNumber` with `--samples`.
- Stores every request in `rpclat.sqlite3` by default.
- Prints median, min, max, latest block, and lag against the newest endpoint.
- Exits `1` when every sample fails, `2` on input or setup errors.

## Usage

Create `endpoints.txt`:

```text
fast https://rpc.one
backup https://rpc.two
```

Run five samples per endpoint:

```sh
python rpclat.py endpoints.txt --samples 5
```

Example output:

```text
LABEL              MEDIAN   MIN   MAX   BLOCK   LAG   OK
fast                  41.8  38.2  55.1  21844321     0   5/5
backup               183.4 170.2 201.7  21844319     2   5/5
```

Use `--json` for machine-readable output. Add `--no-store` to skip sqlite.
Set `--timeout` in seconds and `--db` to move the database file.

## Caveats

- Measures one JSON-RPC method, not full node health.
- Block lag is relative to the highest block seen in the current run.
- Public endpoints rate-limit; keep sample counts low.
- SQLite writes are local only and safe to delete between runs.

## Tests

```sh
python -m unittest discover -s tests -v
```
