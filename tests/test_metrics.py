import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

import clusterwatch as cw

SAMPLE = Path(__file__).resolve().parents[1] / 'examples/healthy.xml'
XML = SAMPLE.read_bytes()


class Metrics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / 'clusterwatch.prom'

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cw.main(list(map(str, args)))
        return code, out.getvalue()

    def test_wrapper_and_legacy(self):
        with patch('clusterwatch.time.time', return_value=100):
            wrapped = b'<pacemaker-result>' + XML + b'<status code="0"/></pacemaker-result>'
            self.assertEqual(cw.prometheus(cw.analyze(XML)), cw.prometheus(cw.analyze(wrapped)))

    def test_public_output(self):
        code, data = self.cli('--xml', SAMPLE, '--prometheus', '--textfile', self.target)
        self.assertEqual(code, 0)
        self.assertEqual(data, self.target.read_text())
        self.assertNotIn('node-a', data)
        self.assertNotIn('virtual-ip', data)
        self.assertIn('clusterwatch_nodes{state="OK"} 2', data)
        self.assertIn('clusterwatch_resources{state="OK"} 1', data)
        self.assertTrue(data.endswith('\n'))

    def test_quorum_loss(self):
        data = cw.prometheus(cw.analyze(XML.replace(b'with_quorum="true"', b'with_quorum="false"')))
        self.assertIn('clusterwatch_quorum 0', data)
        self.assertIn('clusterwatch_status{state="CRITICAL"} 1', data)

    def test_maintenance(self):
        data = cw.prometheus(cw.analyze(XML.replace(b'online=', b'maintenance="true" online=', 1)))
        self.assertIn('clusterwatch_nodes{state="WARNING"} 1', data)

    def test_collection_failure_replaces_ok(self):
        self.cli('--xml', SAMPLE, '--textfile', self.target)
        with patch('clusterwatch.collect', side_effect=FileNotFoundError('private')):
            code, data = self.cli('--textfile', self.target, '--json')
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(data)['status'], 'UNKNOWN')
        metrics = self.target.read_text()
        self.assertNotIn('private', metrics)
        self.assertIn('clusterwatch_status{state="UNKNOWN"} 1', metrics)
        self.assertIn('clusterwatch_status{state="OK"} 0', metrics)
        self.assertIn('clusterwatch_quorum -1', metrics)

    def test_failed_replace_preserves_file(self):
        self.target.write_text('old')
        with patch('clusterwatch.os.replace', side_effect=PermissionError):
            self.assertEqual(self.cli('--xml', SAMPLE, '--textfile', self.target)[0], 3)
        self.assertEqual(self.target.read_text(), 'old')
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_guardrails(self):
        for args in [('--json', '--prometheus'), ('--textfile', 'bad.txt'),
                     ('--xml', self.target, '--textfile', self.target)]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli(*args)

    def test_unknown_over_warning(self):
        data = XML.replace(b'with_quorum="true"', b'').replace(b'managed="true"', b'managed="false"')
        self.assertEqual(cw.analyze(data)['status'], 'UNKNOWN')

    def test_critical_over_unknown(self):
        data = XML.replace(b'with_quorum="true"', b'').replace(b'failed="false"', b'failed="true"')
        self.assertEqual(cw.analyze(data)['status'], 'CRITICAL')

    def test_publisher_preserves_critical(self):
        with patch('clusterwatch.collect', return_value=XML.replace(b'online="true"', b'online="false"')):
            code, _ = self.cli('--publisher', '--textfile', self.target)
        self.assertEqual(code, 0)
        self.assertIn('clusterwatch_status{state="CRITICAL"} 1', self.target.read_text())

    def test_publisher_unknown(self):
        with patch('clusterwatch.collect', return_value=b'<bad'):
            self.assertEqual(self.cli('--publisher', '--textfile', self.target)[0], 3)

    def test_publisher_requires_file(self):
        with self.assertRaises(SystemExit):
            self.cli('--publisher')
