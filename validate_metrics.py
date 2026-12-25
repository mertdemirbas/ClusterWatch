"""Optional independent format check. Requires prometheus-client."""
from pathlib import Path
import subprocess
import sys
import tempfile
from prometheus_client.parser import text_string_to_metric_families

base = Path(__file__).resolve().parent
xml = (base / 'examples/healthy.xml').read_bytes()
cases = [xml, xml.replace(b'managed="true"', b'managed="false"'),
         xml.replace(b'with_quorum="true"', b'with_quorum="false"'), b'<bad']
with tempfile.TemporaryDirectory() as root:
    src = Path(root) / 'sample.xml'
    dst = Path(root) / 'snapshot.prom'
    for code, state in enumerate(['OK', 'WARNING', 'CRITICAL', 'UNKNOWN']):
        src.write_bytes(cases[code])
        run = subprocess.run([sys.executable, str(base / 'clusterwatch.py'), '--xml', str(src),
                              '--prometheus', '--textfile', str(dst)], stdout=subprocess.PIPE)
        assert run.returncode == code and run.stdout == dst.read_bytes()
        families = list(text_string_to_metric_families(dst.read_text()))
        samples = [s for f in families for s in f.samples]
        assert len(families) == 5 and len(samples) == 14
        assert all(s.timestamp is None for s in samples)
        assert [s.labels['state'] for s in samples if s.name == 'clusterwatch_status' and s.value] == [state]
        print(state, 'exit', code, '5 metric families, 14 samples, file and stdout matched')
