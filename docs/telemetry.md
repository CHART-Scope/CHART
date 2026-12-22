# Telemetry

What CHART's developers can learn about how the software is used, and what
they cannot. A deployed installation **reports by default**; its operator can
[turn that off](#turn-it-off) with one line.

| Question | Source | State |
| --- | --- | --- |
| How many installations are running? | A daily report from each deployed installation | On by default, can be turned off |
| How many times was the code downloaded? | GitHub's clone counts, saved weekly by a workflow | Off until a token is added |
| How many times were the container images pulled? | "Total downloads" on each [package page](https://github.com/orgs/CHART-Scope/packages?repo_name=CHART) | Counted by GitHub |

## Installation report

Once a day, and when its worker restarts, a deployed installation sends
exactly this:

```json
{
  "installation_id": "3f0c9f0e-6a43-4b0e-9d3e-0a2f6f1f7c55",
  "version": "0.1.0",
  "schema_revision": "040_telemetry"
}
```

- `installation_id` is random and made for the first report. It is not
  derived from the server, its address or its owner. It lets two reports from
  one installation count once.
- `version` is the version of the `chart` Python package.
- `schema_revision` is the newest database migration, which shows how recent
  the installed code is.

It never sends people, email addresses, places, the country, health or climate
data, plans, page views, or the server's name. The receiving API refuses a
report with any other field. Nothing is sent before first-run setup is
complete. A report that fails is logged and tried again an hour later; CHART
works the same without it.

### Turn it off

Add this line to `.env.prod`, with nothing after the `=`, and deploy again (or
recreate the `chart-worker` container):

```bash
CHART_TELEMETRY_URL=
```

Do it before the first deploy and nothing is ever sent. The default is set in
`infra/aws/docker-compose.yml`, so `make run` and other ways of running CHART
report nothing unless `CHART_TELEMETRY_URL` is set. An existing deployment
starts reporting when it takes the version that added this. The worker logs
every report it sends.

### Where it goes and how long it is kept

Reports go to `chartforclimateaction.org`, run by Scope Impact, unless the
operator sets `CHART_TELEMETRY_URL` to another address. Only a CHART server running with
`CHART_TELEMETRY_COLLECT=true` accepts them; every other installation answers
404.

That server keeps one row per installation in `telemetry_installation`: the
three values above, and when it was first and last heard from. Each report
replaces the one before, so there is no history. A row is deleted, when the
next report from any installation arrives, once its installation has been
silent for 12 months. Database backups keep a deleted row until they expire
([backups](aws-sandbox.md)).

CHART does not store the sender's IP address with a report. Like any web
request it reaches the network services in front of the server, such as AWS
CloudFront and its firewall, which handle it under their own settings.

Anyone can read the totals, with no ids, at `/telemetry/summary` on the
collecting server (`/chart-core/telemetry/summary` behind the deployed proxy):

```json
{ "known": 4, "active_last_30_days": 3, "active_by_version": { "0.1.0": 3 } }
```

Reports are unauthenticated, so the totals are an indication, not an audit.

## Downloads

GitHub counts clones of the repository and keeps the counts for 14 days
(repository **Insights → Traffic**). `.github/workflows/usage-stats.yml` saves
them each Monday to `clones.csv` on the `usage-stats` branch: date, clones and
unique cloners. GitHub gives totals only, never who cloned. The branch is
public and kept until someone deletes it.

To turn it on, add the repository secret `USAGE_STATS_TOKEN`, a fine-grained
personal access token for this repository with **Administration: read**. The
schedule runs once the workflow is on `main`.

Automated clones, such as CI runs, may be counted too, so read the trend and
not the number. The same goes for image pulls, which include CHART's own
deployments.

## Not telemetry: the activity log

Each installation also keeps its own activity log (`audit_event`): signed-in
people's page views, sign-ins and prediction runs, with their user id. It
stays in that installation's database and is never part of a report.
`chart-purge-audit-events` deletes entries older than 30 days when the
operator runs it; no deployment schedules it today.
