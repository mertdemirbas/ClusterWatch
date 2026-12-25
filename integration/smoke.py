"""Run from the repository root with prometheus and node_exporter on PATH."""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
http = build_opener(ProxyHandler({}))


def address():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return '127.0.0.1:' + str(sock.getsockname()[1])


def check(directory, children):
    node, prom = address(), address()
    exporter = shutil.which('node_exporter') or 'prometheus-node-exporter'
    config = directory / 'prometheus.yml'
    config.write_text(f"""global:
  scrape_interval: 1s
  evaluation_interval: 1s
rule_files: [{json.dumps(str(ROOT / 'monitoring/rules.yml'))}]
scrape_configs:
  - job_name: test
    static_configs:
      - targets: ['{node}']
        labels: {{clusterwatch: enabled}}
""")
    for command in ([exporter, '--web.listen-address=' + node, '--collector.disable-defaults',
                     '--collector.textfile', '--collector.textfile.directory=' + str(directory)],
                    ['prometheus', '--web.listen-address=' + prom, '--config.file=' + str(config),
                     '--storage.tsdb.path=' + str(directory / 'db')]):
        children.append(subprocess.Popen(command, stdout=subprocess.DEVNULL))

    def wait_for(query):
        url = 'http://' + prom + '/api/v1/query?' + urlencode({'query': query})
        for _ in range(60):
            if any(child.poll() is not None for child in children):
                raise RuntimeError('Monitoring process stopped')
            try:
                with http.open(url, timeout=2) as response:
                    if json.load(response)['data']['result']:
                        return
            except OSError:
                pass
            time.sleep(0.5)
        raise RuntimeError('No match for ' + query)

    sample = (ROOT / 'examples/healthy.xml').read_bytes()
    src, dst = directory / 'sample.xml', directory / 'clusterwatch.prom'
    for data, state, code in [(sample, 'OK', 0),
                              (sample.replace(b'with_quorum="true"', b'with_quorum="false"'), 'CRITICAL', 2),
                              (b'<bad', 'UNKNOWN', 3), (sample, 'OK', 0)]:
        src.write_bytes(data)
        run = subprocess.run([sys.executable, str(ROOT / 'clusterwatch.py'), '--xml', str(src),
                              '--textfile', str(dst)], stdout=subprocess.DEVNULL)
        if run.returncode != code:
            raise RuntimeError('Unexpected exit for ' + state)
        wait_for('clusterwatch_status{state="' + state + '"} == 1')
        wait_for('node_textfile_scrape_error == 0')
        if state in ('CRITICAL', 'UNKNOWN'):
            wait_for('ALERTS{alertname="ClusterWatch' + state.title() + '"} == 1')
        print(state, 'verified', flush=True)
    wait_for('absent(ALERTS{alertname=~"ClusterWatchCritical|ClusterWatchUnknown"})')
    for panel in json.loads((ROOT / "monitoring/grafana.json").read_text())["panels"]:
        wait_for(panel["targets"][0]["expr"])
        print(panel["title"], "query verified")


if __name__ == '__main__':
    processes = []
    with tempfile.TemporaryDirectory() as temp:
        try:
            check(Path(temp), processes)
        finally:
            for process in processes:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
