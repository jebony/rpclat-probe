import unittest
from unittest import mock

import rpclat


class EndpointParsingTest(unittest.TestCase):
    def test_plain_and_labeled_lines(self):
        text = "# comment\n\nhttps://rpc.one\nfast https://rpc.two\n"
        self.assertEqual(
            rpclat.parse_endpoints(text),
            [("rpc.one", "https://rpc.one"), ("fast", "https://rpc.two")],
        )

    def test_rejects_empty_file(self):
        with self.assertRaises(ValueError):
            rpclat.parse_endpoints("# only comments\n")

    def test_rejects_non_http_url(self):
        with self.assertRaises(ValueError):
            rpclat.parse_endpoints("ftp://rpc.one\n")


class BlockNumberTest(unittest.TestCase):
    def test_hex_block_number(self):
        self.assertEqual(rpclat._block_number("0x10"), 16)

    def test_bad_block_number(self):
        with self.assertRaises(ValueError):
            rpclat._block_number("16")


class ProbeTest(unittest.TestCase):
    def test_probe_collects_samples(self):
        with mock.patch("rpclat._rpc", return_value="0x2a"):
            report = rpclat.probe_endpoint("fast", "https://rpc.one", 2, 1.0)
        self.assertEqual(report.ok_count, 2)
        self.assertEqual(report.block, 42)
        self.assertIsNotNone(report.median_ms)
        self.assertEqual(len(report.samples), 2)

    def test_probe_records_errors(self):
        with mock.patch("rpclat._rpc", side_effect=RuntimeError("boom")):
            report = rpclat.probe_endpoint("down", "https://rpc.two", 1, 1.0)
        self.assertEqual(report.ok_count, 0)
        self.assertIsNone(report.median_ms)
        self.assertIn("RuntimeError: boom", report.samples[0].error or "")


if __name__ == "__main__":
    unittest.main()
