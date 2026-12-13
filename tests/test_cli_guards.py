import tempfile
import unittest
from pathlib import Path

import rpclat


class CliGuardTest(unittest.TestCase):
    def test_zero_samples_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            endpoint_file = Path(tmp) / "endpoints.txt"
            endpoint_file.write_text("one https://rpc.one\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as caught:
                rpclat.main([str(endpoint_file), "--samples", "0"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
