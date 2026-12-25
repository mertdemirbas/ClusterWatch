"""Synthetic regression cases for ambiguous Pacemaker command results."""
import unittest
from pathlib import Path
import clusterwatch as cw

HEALTHY = (Path(__file__).resolve().parents[1] / 'examples/healthy.xml').read_bytes()


class SnapshotValidation(unittest.TestCase):
    def test_missing_command_status(self):
        data = b'<pacemaker-result>' + HEALTHY + b'</pacemaker-result>'
        self.assertEqual(cw.analyze(data)['status'], 'UNKNOWN')

    def test_conflicting_command_status(self):
        data = (b'<pacemaker-result>' + HEALTHY +
                b'<status code="0"/><status code="1"/></pacemaker-result>')
        self.assertEqual(cw.analyze(data)['status'], 'UNKNOWN')

    def test_multiple_snapshots(self):
        data = (b'<pacemaker-result>' + HEALTHY * 2 +
                b'<status code="0"/></pacemaker-result>')
        self.assertEqual(cw.analyze(data)['status'], 'UNKNOWN')

    def test_unknown_xml_encoding(self):
        data = b'<?xml version="1.0" encoding="unknown-char-set"?>' + HEALTHY
        self.assertEqual(cw.analyze(data)['status'], 'UNKNOWN')
