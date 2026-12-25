# Changelog

## 0.2.0rc1 (unreleased)

- Add fixed-cardinality Prometheus output and atomic node_exporter textfiles.
- Treat ambiguous result wrappers and unsupported XML encodings as UNKNOWN.
- Add regression tests and an optional independent metrics parser check.

## v0.1.0 - Initial preview

- Read-only Pacemaker XML snapshot analysis: quorum, DC, nodes, resources, fencing configuration and recorded failures.
- Local crm_mon collection with legacy fallback, offline XML and JSON reports.
- Synthetic fixtures and Python CI tests.
- No direct Corosync ring/link checks; live cluster and schema compatibility validation are pending.

MIT licensed. This is an early preview, not a production-ready release. See README.md for usage, requirements and limitations.
