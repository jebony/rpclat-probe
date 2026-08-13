import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import rpclat


class StoreTest(unittest.TestCase):
    def test_store_writes_run_and_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "probe.sqlite3")
            report = rpclat.EndpointReport(
                label="one",
                url="https://rpc.one",
                samples=[rpclat.Sample("one", "https://rpc.one", 12.5, 7, True)],
                median_ms=12.5,
                min_ms=12.5,
                max_ms=12.5,
                block=7,
                ok_count=1,
            )
            run_id = rpclat.store_results(db_path, [report], "2024-01-01T00:00:00+00:00")
            conn = sqlite3.connect(db_path)
            try:
                run_count = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
                sample = conn.execute(
                    "SELECT label, block, ok FROM samples WHERE run_id = ?", (run_id,)
                ).fetchone()
            finally:
                conn.close()
        self.assertEqual(run_count, 1)
        self.assertEqual(sample, ("one", 7, 1))


class CliTest(unittest.TestCase):
    def test_json_mode_without_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            endpoint_file = Path(tmp) / "endpoints.txt"
            endpoint_file.write_text("one https://rpc.one\n", encoding="utf-8")
            out = io.StringIO()
            with mock.patch("rpclat._rpc", return_value="0x20"):
                with redirect_stdout(out):
                    code = rpclat.main(
                        [str(endpoint_file), "--samples", "1", "--no-store", "--json"]
                    )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertIsNone(payload["run_id"])
        self.assertEqual(payload["endpoints"][0]["block"], 32)


if __name__ == "__main__":
    unittest.main()
