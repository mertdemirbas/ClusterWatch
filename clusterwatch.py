#!/usr/bin/env python3
"""Read-only Pacemaker cluster snapshot checks."""
import argparse
import json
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
    except ET.ParseError:
        add('UNKNOWN', 'xml', 'Malformed XML')
        return finish()
    if root.tag == 'pacemaker-result':
        status = root.find('status')
        if status is not None and status.get('code') != '0':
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--xml', type=Path, help='Analyze a saved snapshot instead of querying the local cluster')
    p.add_argument('--json', action='store_true')
    p.add_argument('--timeout', type=int, default=15, help='Seconds per crm_mon attempt')
    args = p.parse_args(argv)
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
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print('ClusterWatch:', report['status'])
        for f in report['findings']:
            print(f"{f['status']:8} {f['check']}: {f['detail']}")
    return CODES[report['status']]


if __name__ == '__main__':
    sys.exit(main())
