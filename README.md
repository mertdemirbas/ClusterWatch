# ClusterWatch

[![Tests](https://github.com/mertdemirbas/ClusterWatch/actions/workflows/tests.yml/badge.svg)](https://github.com/mertdemirbas/ClusterWatch/actions/workflows/tests.yml)

A lightweight, read-only command-line health checker for Pacemaker clusters, including clusters using Corosync. It analyzes a single `crm_mon` XML snapshot, without changing cluster configuration, restarting services, or collecting credentials.

## Monitoring integration

[Lab setup and verification](deploy/README.md) · [Alert rules](monitoring/rules.yml) · [Grafana dashboard](monitoring/grafana.json)

Run `python3 integration/smoke.py` with Prometheus and node_exporter installed to reproduce a quorum loss, unreadable snapshot and recovery without a live cluster. The optional `--publisher` mode requires `--textfile` and returns 0 for successfully published OK, WARNING or CRITICAL reports. UNKNOWN still returns 3.

## Quick start

Requires Python 3.7+ (use a maintained version where possible). No external Python dependencies. Live collection requires `crm_mon` and sufficient local cluster permissions.

```sh
python3 clusterwatch.py --xml examples/healthy.xml
python3 clusterwatch.py --xml examples/healthy.xml --json
python3 clusterwatch.py
python3 clusterwatch.py --json --timeout 10
python3 -m unittest discover -s tests -v
```

## 0.2.0rc2 · Prometheus

Run a safe offline preview in the repository directory.

```sh
python3 clusterwatch.py --xml examples/healthy.xml --prometheus
python3 clusterwatch.py --xml examples/healthy.xml --json --textfile ./demo.prom
```

For local live collection, choose one trusted existing directory configured with
node_exporter's `--collector.textfile.directory`. Give the collecting account permission
to run crm_mon and write there. Use a dedicated file and a single writer. Example
for a once-per-minute scheduler (adapt both paths to your environment):

```sh
python3 /opt/clusterwatch/clusterwatch.py --timeout 10 --textfile /var/lib/node_exporter/textfile_collector/clusterwatch.prom
```

The CLI still prints its report. Protect logs containing identifiers. The .prom
file is published with mode 0644 via same-directory replacement. Each run replaces
the previous file, including on collection errors (UNKNOWN). Publication failure
returns 3 and may leave old metrics. Never schedule a saved XML file as a live probe.

| Gauge | Interpretation |
| --- | --- |
| clusterwatch_status{state} | One of OK, WARNING, CRITICAL, UNKNOWN equals 1 |
| clusterwatch_quorum | 1 present, 0 lost, -1 unavailable |
| clusterwatch_nodes{state} | Node records by check result |
| clusterwatch_resources{state} | Resource records by result, including repeated instances |
| clusterwatch_last_run_timestamp_seconds | Unix generation time, even for UNKNOWN. This does not date the XML. |

Zero counts can mean missing data. Check status first. Example PromQL for a 60-second schedule:

```promql
clusterwatch_status{state=~"CRITICAL|UNKNOWN"} == 1
time() - clusterwatch_last_run_timestamp_seconds > 180
up{job="node",instance="host:9100"} == 1 unless on(job,instance) clusterwatch_last_run_timestamp_seconds
```

Adapt job and instance to each expected exporter. Monitor exporter downtime separately.
Verify the exporter exposes the five gauges and check node_textfile_scrape_error.

Optional independent format check in a test environment with prometheus-client installed:
`python3 validate_metrics.py`. The collector itself needs only the standard library.
Synthetic tests cover both wrapper styles. A pacemaker-result wrapper must contain
exactly one direct status and one crm_mon. Legacy bare crm_mon needs no status.

## Health checks

| Check | Policy |
| --- | --- |
| Designated controller | Missing DC is critical |
| Quorum | Lost quorum is critical |
| Nodes | Offline/unclean is critical; standby or maintenance is a warning |
| Resources | Failed/blocked is critical; inactive or unmanaged is a warning |
| Fencing | Disabled STONITH is a warning when reported |
| Failed actions | Recorded failures are warnings; they may be historical |
| Missing or malformed data | Unknown rather than healthy |

Exit codes: OK=0, WARNING=1, CRITICAL=2, UNKNOWN=3. Critical findings take precedence over unknowns, then warnings. This is a conservative snapshot policy, not a definitive service-availability or fencing-safety guarantee. An intentionally stopped resource or planned offline node may trigger an alert.

ClusterWatch uses `crm_mon -1 -r --output-as=xml` with a fallback to `crm_mon -1 -r -X`. It handles legacy `crm_mon` and newer `pacemaker-result` wrappers. Collection timeout applies per attempt. No network connections are initiated by ClusterWatch itself. Reports may include node and resource names; redact them before sharing. Offline input must be trusted UTF-8 XML, maximum 4 MiB; DTDs are not supported.

## Status and limitations

Early v0.2 release candidate, tested with synthetic XML snapshots and mocked command execution. Not yet validated against live RHEL/Pacemaker/Corosync installations. Schema variation can produce UNKNOWN or omit version-specific checks. Does not directly inspect Corosync membership, ring/link health, fencing execution, replication, application readiness, or desired resource placement. OK means no issue was found by the implemented checks, not that every cluster component is healthy. Not a replacement for production monitoring or vendor support.

## Roadmap

- Validate against anonymized Pacemaker 1.1, 2.x and 3.x snapshots.
- Add direct Corosync quorum and link diagnostics.
- Add policy configuration for planned maintenance and expected resource state.
- Add optional integration with InfraGuard.

## References

- [ClusterLabs Pacemaker documentation](https://clusterlabs.org/pacemaker/doc/)
- [crm_mon manual](https://manpages.debian.org/testing/pacemaker-cli-utils/crm_mon.8.en.html)

## Contributing

Bug reports and pull requests are welcome. Include reproducible steps and sanitized XML fixtures; never include production credentials, customer data or proprietary code.

## License

MIT. See [LICENSE](LICENSE).

## Related projects

- [InfraGuard](https://github.com/mertdemirbas/InfraGuard) — Read-only Linux health checks.
- [LogPilot](https://github.com/mertdemirbas/LogPilot) — Local log and Oracle error-code summaries.

These are independent early-stage projects; the links do not imply implemented integrations.
