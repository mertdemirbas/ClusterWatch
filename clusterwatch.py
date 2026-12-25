#!/usr/bin/env python3
"""Read-only Pacemaker cluster snapshot checks."""
import argparse
import json
import os
import tempfile
import time
from collections import Counter
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

CODES = {'OK': 0, 'WARNING': 1, 'CRITICAL': 2, 'UNKNOWN': 3}
PRIORITY = ('CRITICAL', 'UNKNOWN', 'WARNING', 'OK')
LIMIT = 4 * 1024 * 1024


def analyze(xml):
    findings = []
    def add(level, check, detail):
        findings.append(dict(status=level, check=check, detail=detail))
    def finish():
        states = {f['status'] for f in findings}
        status = next((s for s in PRIORITY if s in states), 'UNKNOWN')
        return dict(status=status, findings=findings)
    if len(xml) > LIMIT or b'\x00' in xml or b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():
        add('UNKNOWN', 'xml', 'Unsupported or oversized XML input')
        return finish()
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, LookupError, ValueError):
        add('UNKNOWN', 'xml', 'Malformed XML')
        return finish()
    if root.tag == 'pacemaker-result':
        statuses = root.findall('status')
        if len(statuses) != 1 or len(root.findall('crm_mon')) != 1:
            add('UNKNOWN', 'command', 'Expected one command status and one snapshot')
            return finish()
        if statuses[0].get('code') != '0':
            add('UNKNOWN', 'command', 'Pacemaker reported an unsuccessful query')
            return finish()
        root = root.find('crm_mon')
    if root is None or root.tag != 'crm_mon':
        add('UNKNOWN', 'xml', 'Unrecognized crm_mon output')
        return finish()
    dc = root.find('summary/current_dc')
    if dc is None or dc.get('present') not in ('true', 'false'):
        add('UNKNOWN', 'dc', 'DC presence not reported')
    elif dc.get('present') == 'false':
        add('CRITICAL', 'dc', 'No designated controller')
    else:
        add('OK', 'dc', dc.get('name', 'Present'))
        q = dc.get('with_quorum')
        add({'true': 'OK', 'false': 'CRITICAL'}.get(q, 'UNKNOWN'), 'quorum', {'true': 'Quorate', 'false': 'Quorum lost'}.get(q, 'Not reported'))
    options = root.find('summary/cluster_options')
    if options is not None and options.get('stonith-enabled') == 'false':
        add('WARNING', 'fencing', 'STONITH disabled')
    nodes = root.find('nodes')
    if nodes is None or not nodes.findall('node'):
        add('UNKNOWN', 'nodes', 'No node inventory reported')
    else:
        for node in nodes.findall('node'):
            name = node.get('name', node.get('id', '?'))
            if node.get('unclean') == 'true': level, detail = 'CRITICAL', 'Unclean node'
            elif node.get('online') == 'false': level, detail = 'CRITICAL', 'Offline'
            elif node.get('online') != 'true' or node.get('unclean') != 'false': level, detail = 'UNKNOWN', 'Incomplete node state'
            elif any(node.get(k) == 'true' for k in ('standby', 'maintenance', 'pending', 'shutdown')): level, detail = 'WARNING', 'Standby, maintenance or transition'
            else: level, detail = 'OK', 'Online'
            add(level, 'node:' + name, detail)
    resources = root.find('resources')
    if resources is None:
        add('UNKNOWN', 'resources', 'Resource inventory missing; use --inactive')
    else:
        entries = resources.findall('.//resource')
        if not entries:
            add('UNKNOWN', 'resources', 'No resource instances reported')
        for resource in entries:
            name = resource.get('id', '?')
            if resource.get('failed') == 'true' or resource.get('blocked') == 'true': level, detail = 'CRITICAL', 'Failed or blocked'
            elif resource.get('managed') == 'false' or resource.get('orphaned') == 'true': level, detail = 'WARNING', 'Unmanaged or orphaned'
            elif any(resource.get(k) not in ('true', 'false') for k in ('active', 'managed', 'failed', 'blocked')): level, detail = 'UNKNOWN', 'Incomplete resource state'
            elif resource.get('active') == 'false': level, detail = 'WARNING', 'Inactive; verify desired state'
            else: level, detail = 'OK', resource.get('role', 'Active')
            add(level, 'resource:' + name, detail)
    failures = root.find('failures')
    if failures is not None and len(failures):
        add('WARNING', 'failed-actions', f'{len(failures)} recorded failure entries; may be historical')
    return finish()


def collect(timeout):
    # Legacy -X is supported by older Pacemaker versions; newer versions use --output-as.
    for args in (['crm_mon', '-1', '-r', '--output-as=xml'], ['crm_mon', '-1', '-r', '-X']):
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        if p.returncode == 0:
            return p.stdout
    raise RuntimeError('crm_mon query failed; check cluster access and command support')


def prometheus(report):
    """Fixed series only. Never expose identifiers or diagnostic messages."""
    lines = []
    def gauge(name, help_text, samples):
        name = 'clusterwatch_' + name
        lines.extend([f'# HELP {name} {help_text}', f'# TYPE {name} gauge'])
        lines.extend(f'{name}{labels} {value}' for labels, value in samples)

    findings = report['findings']
    gauge('last_run_timestamp_seconds', 'Unix time of analysis including failed attempts.',
          [('', int(time.time()))])
    gauge('status', 'One active overall state per report.',
          [(f'{{state="{state}"}}', int(report['status'] == state)) for state in CODES])
    gauge('quorum', 'Quorum present (1), lost (0), or unknown (-1).',
          [('', next(({'OK': 1, 'CRITICAL': 0}.get(f['status'], -1)
                      for f in findings if f['check'] == 'quorum'), -1))])
    counts = Counter((f['check'].split(':', 1)[0], f['status'])
                     for f in findings if ':' in f['check'])
    for kind in ('node', 'resource'):
        gauge(kind + 's', 'Reported ' + kind + ' entries by check state.',
              [(f'{{state="{state}"}}', counts[kind, state]) for state in CODES])
    return '\n'.join(lines) + '\n'


def write_textfile(target, data):
    """Keep partial writes out of node_exporter's *.prom scan."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='ascii', dir=target.parent,
                                         prefix='.clusterwatch-', delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.chmod(0o644)
        os.replace(tmp, target)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--xml', type=Path, help='Analyze a saved snapshot instead of querying the local cluster')
    p.add_argument('--version', action='version', version='ClusterWatch 0.2.0rc2')
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument('--json', action='store_true')
    fmt.add_argument('--prometheus', action='store_true', help='Print Prometheus metrics')
    p.add_argument('--textfile', type=Path, help='Also atomically write a node_exporter .prom file')
    p.add_argument('--timeout', type=int, default=15, help='Seconds per crm_mon attempt')
    p.add_argument('--publisher', action='store_true',
                   help='Exit 0 after publishing known states, including warnings and critical findings')
    args = p.parse_args(argv)
    if args.publisher and not args.textfile:
        p.error('--publisher requires --textfile')
    if args.textfile:
        if args.textfile.suffix != '.prom':
            p.error('--textfile must end in .prom')
        if args.xml and args.xml.resolve() == args.textfile.resolve():
            p.error('Input and output must be distinct')
    if not 1 <= args.timeout <= 120:
        p.error('timeout must be between 1 and 120 seconds')
    try:
        if args.xml:
            with args.xml.open('rb') as stream:
                xml = stream.read(LIMIT + 1)
        else:
            xml = collect(args.timeout)
        report = analyze(xml)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        report = {'status': 'UNKNOWN', 'findings': [{'status': 'UNKNOWN', 'check': 'collection', 'detail': str(exc)}]}
    if args.textfile or args.prometheus:
        data = prometheus(report)
        if args.textfile:
            try:
                write_textfile(args.textfile, data)
            except OSError as exc:
                print(f'Cannot publish metrics: {exc}', file=sys.stderr)
                return 3
    if args.prometheus:
        sys.stdout.write(data)
    elif args.json:
        print(json.dumps(report, indent=2))
    else:
        print('ClusterWatch:', report['status'])
        for f in report['findings']:
            print(f"{f['status']:8} {f['check']}: {f['detail']}")
    if args.publisher and report['status'] != 'UNKNOWN':
        return 0
    return CODES[report['status']]


if __name__ == '__main__':
    sys.exit(main())

