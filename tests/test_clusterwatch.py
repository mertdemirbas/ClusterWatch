import unittest
from unittest.mock import patch
from pathlib import Path
import subprocess
import clusterwatch as cw

SAMPLE = (Path(__file__).resolve().parents[1] / 'examples' / 'healthy.xml').read_bytes()

class ClusterTests(unittest.TestCase):
    def check(self, old, new, status):
        self.assertEqual(cw.analyze(SAMPLE.replace(old, new))['status'], status)

    def test_healthy(self): self.assertEqual(cw.analyze(SAMPLE)['status'], 'OK')
    def test_quorum(self): self.check(b'with_quorum="true"', b'with_quorum="false"', 'CRITICAL')
    def test_no_dc(self): self.check(b'present="true"', b'present="false"', 'CRITICAL')
    def test_offline(self): self.check(b'online="true"', b'online="false"', 'CRITICAL')
    def test_unclean(self): self.check(b'unclean="false"', b'unclean="true"', 'CRITICAL')
    def test_failed(self): self.check(b'failed="false"', b'failed="true"', 'CRITICAL')
    def test_blocked(self): self.check(b'blocked="false"', b'blocked="true"', 'CRITICAL')
    def test_inactive(self): self.check(b'active="true"', b'active="false"', 'WARNING')
    def test_unmanaged(self): self.check(b'managed="true"', b'managed="false"', 'WARNING')
    def test_fencing(self): self.check(b'stonith-enabled="true"', b'stonith-enabled="false"', 'WARNING')
    def test_missing_field(self): self.check(b'with_quorum="true"', b'', 'UNKNOWN')
    def test_failures(self): self.check(b'</crm_mon>', b'<failures><failure/></failures></crm_mon>', 'WARNING')
    def test_wrapper(self): self.assertEqual(cw.analyze(b'<pacemaker-result>'+SAMPLE+b'<status code="0"/></pacemaker-result>')['status'], 'OK')
    def test_wrapper_error(self): self.assertEqual(cw.analyze(b'<pacemaker-result>'+SAMPLE+b'<status code="1"/></pacemaker-result>')['status'], 'UNKNOWN')
    def test_bad_xml(self): self.assertEqual(cw.analyze(b'<bad')['status'], 'UNKNOWN')
    def test_empty(self): self.assertEqual(cw.analyze(b'<crm_mon/>')['status'], 'UNKNOWN')
    def test_dtd(self): self.assertEqual(cw.analyze(b'<!DOCTYPE a><a/>')['status'], 'UNKNOWN')
    @patch('clusterwatch.subprocess.run')
    def test_fallback(self, run):
        run.side_effect = [subprocess.CompletedProcess([], 1, b'', b''), subprocess.CompletedProcess([], 0, SAMPLE, b'')]
        self.assertEqual(cw.collect(1), SAMPLE)
        self.assertEqual(run.call_count, 2)
    @patch('clusterwatch.subprocess.run', side_effect=FileNotFoundError)
    def test_missing_command(self, run): self.assertEqual(cw.main(['--json']), 3)

if __name__ == '__main__': unittest.main()
