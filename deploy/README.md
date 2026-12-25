# Test deployment

Use an isolated Linux lab first. This example assumes systemd, Python 3.7+ at
/usr/bin/python3 and local Pacemaker access. Check the actual interpreter version.
An older distribution Python may require editing ExecStart. No package manager
or cluster changes are performed by the collector.

1. Provision a dedicated non-login clusterwatch user and group using site policy.
   Grant only the read access needed for crm_mon. If access fails, check local
   permissions, cluster ACLs and SELinux policy. Do not disable enforcement.
2. From a reviewed checkout, install the root-owned script and test its output
   as the service account. Review the findings before enabling the timer.

```sh
sudo install -D -m 0755 clusterwatch.py /opt/clusterwatch/clusterwatch.py
sudo -u clusterwatch /usr/bin/python3 /opt/clusterwatch/clusterwatch.py --json
sudo install -m 0644 deploy/clusterwatch.service deploy/clusterwatch.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start clusterwatch.service
sudo systemctl status clusterwatch.service
```

3. Verify /var/lib/clusterwatch/clusterwatch.prom. The unit creates that state
   directory. Configure node_exporter to read it with --collector.textfile.directory.
   Preserve existing collectors. If sharing an existing directory, adapt the unit's
   output path, write permissions and systemd ReadWritePaths first. Use one file
   per exporter. Check the metrics endpoint and node_textfile_scrape_error.
4. Enable with `sudo systemctl enable --now clusterwatch.timer`. The service uses
   --publisher so a successfully published CRITICAL or WARNING is a successful
   job. UNKNOWN still exits 3. Monitor clusterwatch_status independently.
5. Add monitoring/rules.yml to Prometheus rule_files. Label only participating
   scrape targets with clusterwatch="enabled" for the missing-data alert.
   Configure a separate exporter-down alert. Validate before reload. Test alert
   routing independently. Import monitoring/grafana.json through Grafana's
   dashboard import and choose the Prometheus data source.

To roll back, disable the timer with `sudo systemctl disable --now clusterwatch.timer`,
stop the service, remove the target label and associated monitoring configuration
and retire the dedicated .prom file to avoid stale alerts. Restore previous units
and exporter settings if applicable, then run daemon-reload.

## Reproduce the local integration check

Use an isolated workstation with prometheus, promtool and node_exporter
(or prometheus-node-exporter) on PATH. The smoke test starts temporary processes
on loopback and only reads synthetic XML. Run from the repository root.

```sh
python3 -m unittest discover -s tests -v
systemd-analyze verify deploy/clusterwatch.service deploy/clusterwatch.timer
promtool check rules monitoring/rules.yml
(cd monitoring && promtool test rules rules.test.yml)
python3 integration/smoke.py
```

The smoke test checks ingestion, pending alerts, recovery and dashboard queries.
Rule tests simulate firing delays. Neither test covers delivery to Alertmanager,
Grafana rendering, live cluster schemas or service-account access.
