# Action repository

The action repository is the set of reviewed actions CHART recommends: what
to do about a climate-health risk, who does it, when, at what cost, and the
evidence behind it. It appears on the dashboard (**Recommended actions**),
and on **See all recommended actions**. Anyone can browse it at
`/actions` (below). Public Explore does not load the repository.

## The public action repository

`/actions` follows frames 04 and 04a of the "CHART user flow" design canvas.
It lists the published **generic** actions only (`GET /actions?scope=generic`),
in their generic wording; India-only and Kenya-only actions and each
country's wording stay in the signed-in platform. Visitors search the title,
summary, description and tags, and filter by climate hazard, health outcome,
target population, action type, level, responsible department and cost
level; the choices are the values the published actions carry. A card opens
`/actions/{id}` (`GET /actions/{id}`, generic actions only, otherwise
`404 ACTION_NOT_FOUND`): the description and key steps, rationale, expected
outcomes, references and case studies, with the tags, timing and cost beside
them, and a link to the next action. **+ Suggest an action** opens the
suggestion flow.

## Suggesting an action

1. In the actions base, create a table named **Suggested actions** by
   importing [`docs/airtable/suggested-actions.csv`](airtable/suggested-actions.csv)
   (Add or import › CSV file › create a new table). Its columns are all plain
   text, so it needs no option lists. Set `CHART_SUGGESTIONS_TABLE` only if
   the table has another name.
2. Create an Airtable personal access token with `data.records:write` on the
   actions base only and set it as `CHART_SUBMISSION_TOKEN` in the server's
   runtime secrets. Keep the publisher's `AIRTABLE_TOKEN` read-only. Set
   `AIRTABLE_BASE_ID` for a different base. Without the token every send
   returns 503 and the page says the draft is kept. Limit requests to the
   submission path at the public ingress.
3. Assign a reviewer. Set `CHART_ACTION_REVIEW_EMAIL` to the collaborators'
   shared mailbox to use the installation's SMTP settings: each suggestion
   sends a background email with the record ID only. A mail failure logs a
   warning and leaves the row pending. Alternatively, leave the mailbox unset
   and use an Airtable notification on new rows in **Suggested actions**.
4. `/actions/suggest` (frames 05a–05e) asks in seven steps: where the
   action applies (all countries, India only or Kenya only) and who is
   suggesting it; the action, its hazards, outcomes and population; what to
   do, with optional India and Kenya detail, timing, type and level; who is
   responsible; why and what it costs; the evidence; then a review of every
   answer before sending. Only the title, summary and description are
   required: they carry a red asterisk, and **Next** (and **Send
   suggestion**) stay off, with the missing answers listed in red, until
   they are filled. The draft is kept in the browser as it is typed and
   cleared once sent. `POST /actions/submissions` adds one row to
   **Suggested actions** for every scope, with **Where it applies** and
   **Status** "Pending review", every answer as text (tags comma-separated,
   names semicolon-separated) and the submitter's name, organisation and
   email in their own columns. Tags must be the base's own options
   (`core/chart/actions/vocabulary.py`; the web's chips are checked against
   it). CHART returns 201 only after Airtable confirms the row. Invalid
   fields return 422. An unavailable queue returns 503, and the page keeps
   the draft. Check Airtable before resending after an ambiguous timeout.
5. Review the evidence, remove personal data and verify eligibility. Copy an
   accepted suggestion into **Generic actions**, **India-only actions** or
   **Kenya-only actions** with its tags and references, then set its
   **Status** there to **Published**; mark the suggestion's own **Status**
   Accepted or Declined. Nothing in **Suggested actions** is ever published:
   the feed reads only the three action tables.

## How planners see them

- **Dashboard:** actions sit in three columns, before, during and after the
  heat season, from each action's **Season** field. An action tagged with
  several seasons appears in each column. Each card shows its first
  department and its status. The columns scroll above the link to the full
  list. Both views match **Extreme heat** and the selected **Health outcome**
  (**Low birth weight** or **Under-5 mortality**). Missing tags do not match.
  Saved plans match any selected outcome. Links from VRA without an outcome
  open the complete heat repository and preserve that scope when switching views.
  Priority areas appear by name without district dots. Save a plan at the
  end of **Configure plan**.
- **See all recommended actions** has two views, switched beside the title
  and kept in the URL (`view=gantt`):
  - **List:** one card per action. Filters cover department, intervention
    type, cost, timeframe (`season=`) and status.
  - **Gantt chart:** the same actions on the place's 12-month planning
    cycle. Its before, during and after months come from the place's
    [heat-season calendar](#heat-season-calendars); the cycle starts at the
    first preparation month and each card spans its first to last season.
    If the calendar cannot load, the cycle falls back to India's official
    season. A line marks today, and the footnote links to the settings.

## Departments

Each workspace keeps its own departments as rows, never a fixed list
(Settings → **Departments**; [access control](access-control.md)). A new
workspace starts with the action repository's **Responsible department**
options: India's and Kenya's own lists (the **India - …** and **Kenya - …**
columns), the generic list (Health, Disaster management, Meteorology, …)
anywhere else. Workspaces created before this keep their own list
([where the list comes from](access-control.md#where-the-first-departments-come-from)).
Every member picks the ones they work in; departments write adds one (also
from an invitation), and departments manage renames, archives (kept on past
records) or deletes an unused one. A Workspace admin sets which data sources and VRA indicator
groups each department owns: writes to those then need one of its
departments unless the person manages that area. Assigning actions to
departments comes with the action status work.

## Heat-season calendars

Settings → **Heat seasons** (administrators) sets, for every place, which
calendar months are before (preparation), during (response) and after
(review) the heat season, or outside the cycle. Pick a phase, click months to
paint them and **Save**; the preview shows the strip the Gantt chart will
draw from this month on.

- Stored in `heat_season_setting` (migration 033) as twelve letters from
  January: `b`, `d`, `a` or `o`. Read from the first preparation month they
  must run before, during, after, then off, with at least one during month.
- A place without its own calendar inherits its nearest ancestor's (a
  district its state's), and a country without one uses its official season
  from `chart/climate/heat_seasons.json` with the four months before it as
  preparation and the rest as review. **Use <parent>** drops a place's own
  calendar so it inherits again.
- `GET /heat-seasons` and `GET /heat-seasons/{geography_id}` are open to
  dashboard readers for places in their scope; `PUT` and `DELETE` are for
  `chart_admin` and write a `heat_season_changed` audit event.

## How actions get from curators to the app

```
Airtable base                 GitHub Action               Public S3 bucket            CHART API
"CHART actions"  ──────────▶  publish-actions.yml  ────▶  chart-actions-   ──────▶  GET /actions
(editing, review)  Published  (holds the token)           repository/v1/            (cache, fallback)
                   rows only                              actions.json, images/
```

1. **Curators edit in Airtable.** A row reaches the app only when its
   **Status** is **Published**. Draft and Declined rows never leave Airtable.
2. **The publisher copies Published rows to a feed file.** It runs hourly,
   on demand, or when Airtable asks it to (below). It writes only the
   allowed fields to the feed, and copies pictures and PDFs beside it.
3. **The app reads that file**, from the deployment's private bucket with
   its own AWS role. It needs no Airtable account or key. Anyone who runs
   CHART can point it at their own feed instead, or use the copy bundled
   with the app.

The app serves the feed's pictures and PDFs to browsers itself
(`/actions/files/...`), so nothing in the bucket is reachable without
signing in to AWS.

## What curators need to know

- **Publish:** set **Status** to **Published**. The app shows the change
  within about an hour, or at once if someone runs the workflow (below).
  Allow up to 5 minutes more for the API's cache.
- **Unpublish:** set **Status** to **Draft** or **Declined**. The action
  disappears at the next publish.
- **Country:**
  - Rows in **Generic actions** apply everywhere.
  - Rows in **India-only actions** and **Kenya-only actions** apply only
    there.
  - On a generic row, the **India - …** and **Kenya - …** description,
    rationale and cost reasoning follow the generic text for places in that
    country; their departments and stakeholders replace the generic ones.
- **Writing text:** use plain text.
  - A blank line starts a new paragraph.
  - Lines starting with `•`, `-` or `1.` become a list.
  - In **References** and **Case studies**, put one per line as
    `Citation: https://…`.
- **Timing:** **Year-round** counts for before, during and after the heat
  season.
- **Images:** attach the action's cover picture to **Thumbnail Icon** (the
  first one is used; the list card shows it, and the action-type emoji when
  there is none) and supporting pictures to **Image Attachments**. They are
  copied to S3, because Airtable's own links expire after a few hours.
- **Documents:** a PDF in **Image Attachments** is published as a document
  with Airtable's picture of its first page. The action panel shows that
  page. Open it to preview the PDF, then choose **Download PDF** to save it under
  its own name. Other files there, such as web pages Airtable saved from a
  pasted link, are not published: put links in **References** as
  `Title: https://…` instead.
- **Triggers:** **Trigger alert level**, **Trigger threshold**, **Trigger
  threshold unit** and **Trigger lead time (days)** are published as they
  are, next to the free-text **CHART decision trigger**.
- **Unfiled images from old repositories:** a holding table for pictures from
  earlier versions; it is never published. Move a picture onto an action to
  publish it.
- **Never published:** **Contact email**, **Submitted by**, **Organisation**,
  **Note to reviewers** and **Other stakeholders (free text)**. They stay in
  Airtable.

The publisher refuses to publish a feed with no actions, so unpublishing
every row by mistake does not empty the app.
When Airtable answers busy or failing (429 or 5xx), it reads the page again,
up to three times; if it still fails, the run stops before uploading
anything and names the table and Airtable's message, never the token.

## Running the publisher

### From GitHub (normal)

**Actions → Publish actions → Run workflow** publishes immediately. The same
workflow runs every hour. If nothing changed since the live feed, it uploads
nothing. Each run keeps the feed it built as a downloadable artifact.

It needs, once (see [one-time setup](#one-time-setup)):

| Where | Name | What |
| --- | --- | --- |
| Repository secret | `AIRTABLE_TOKEN` | Airtable personal access token: scope `data.records:read`, access to the actions base only |
| Repository variable | `AWS_ACTIONS_PUBLISH_ROLE_ARN` | IAM role the workflow assumes to write `s3://chart-actions-repository/v1/*` |

### From a laptop

```bash
export AIRTABLE_TOKEN=...      # read-only token, never committed
make actions-publish           # needs AWS credentials that can write the bucket
make actions-snapshot          # refresh the copy bundled with the API, then commit it
```

`make actions-snapshot` writes `core/chart/actions/actions.json`. The API
uses that copy when the public feed cannot be read. Refresh it when the
published actions change meaningfully.

## How the app reads the feed

The API (`core/chart/actions/feed.py`) reads `CHART_ACTIONS_URL`:

| `CHART_ACTIONS_URL` | Effect |
| --- | --- |
| unset or empty | Only the bundled copy, no network |
| `s3://bucket/key` | A private feed, read with the process's AWS credentials (on the server, the instance role). The deployment sets `s3://chart-actions-repository/v1/actions.json` |
| `https://…` | A feed someone serves publicly, in the format below |

- The feed is cached for `CHART_ACTIONS_CACHE_SECONDS` (default 300).
- If the feed cannot be read, or fails validation, the API keeps serving the
  last good copy. Before any good read, it serves the bundled copy. Either
  way it retries after the cache period.
- `GET /actions` reports which copy it served (`source`: `feed` or
  `bundled`) and the feed's `published_at`.
- `GET /actions/files/{images|documents}/{name}` serves a picture, a PDF
  preview or a PDF inline, and `GET /actions/documents/{name}` serves a PDF
  as a download, both read from beside the feed the same way as the feed.
  Only files the current feed names are served. The web app rewrites every
  feed URL to these routes, so the bucket needs no public access.

`GET /actions?geography=<id>` returns the actions for that place's country,
in that country's wording. Without a geography it returns every action with
the generic wording; `scope=generic` keeps only the actions for every
country (it takes no geography: `422 SCOPE_TAKES_NO_GEOGRAPHY`). The endpoint is public, like the feed. An unknown
geography gets `404 GEOGRAPHY_NOT_FOUND`.

`GET /actions/documents/<name>.pdf` returns a published PDF as a download
(`Content-Disposition: attachment`, the Airtable file name). It serves only
a PDF the current feed lists, read from `documents/` beside
`CHART_ACTIONS_URL`, never from a URL in the feed; anything else is
`404 DOCUMENT_NOT_FOUND`, and an unreadable file `502 DOCUMENT_UNAVAILABLE`.
The S3 bucket sends no CORS headers, so the browser cannot save the file
under its name straight from S3.

## Feed format (schema version 1)

`core/chart/actions/schemas.py` is the authoritative definition. A feed
containing any field not listed below fails validation and is not served.

```json
{
  "schema_version": 1,
  "published_at": "2026-11-06T10:00:00+00:00",
  "source": "CHART actions (Airtable)",
  "actions": [
    {
      "id": "reczqjV8AXlBqBXD7",
      "title": "Provide pregnancy-specific heat health counselling to pregnant women",
      "summary": "…",
      "description": "Plain text; blank lines and •/1. lists as above",
      "countries": [],
      "hazards": ["Extreme heat"],
      "health_outcomes": ["Low birth weight", "Preterm birth"],
      "target_populations": ["Pregnant women"],
      "action_types": ["Behaviour change and communication"],
      "levels": ["Community"],
      "seasons": ["before", "during"],
      "departments": ["Health"],
      "stakeholders": ["Community health worker"],
      "cost_level": "Low",
      "cost_reasoning": "…",
      "rationale": "…",
      "expected_outcomes": "One outcome per line",
      "decision_trigger": "…",
      "trigger_sources": ["Met service heat alert"],
      "trigger_alert_level": "Orange",
      "trigger_threshold": 37.5,
      "trigger_threshold_unit": "°C",
      "trigger_lead_days": 3,
      "references": [{"citation": "WHO India, Beat the heat", "url": "https://…"}],
      "case_studies": [],
      "thumbnail": {"url": "https://…/images/att456.png", "filename": "icon.png"},
      "images": [{"url": "https://…/images/att123.png", "filename": "kit.png"}],
      "documents": [
        {
          "url": "https://…/documents/att789.pdf",
          "filename": "Heat guide.pdf",
          "preview_url": "https://…/documents/att789-preview.png"
        }
      ],
      "by_country": {
        "KE": {"stakeholders": ["CHP", "CHA"], "departments": ["Ministry of Health; county health departments"]}
      }
    }
  ]
}
```

- `countries`: ISO 3166-1 alpha-2 codes; empty means every country.
- `seasons`: `before`, `during` and/or `after` the heat season.
- `cost_level`: one of `No additional cost`, `Low`, `Medium`, `High`,
  `Variable`, or `null` when not yet assessed.
- `thumbnail`: the cover picture, or `null`; `images`: supporting pictures;
  `documents`: PDFs, each with `preview_url` (its first page) or `null`.
- `trigger_*`: each may be `null` when not filled in.
- `by_country`: may set `description`, `rationale` and `cost_reasoning`
  (shown after the generic text) and `departments` and `stakeholders`
  (shown instead of the generic lists).
- **Self-hosting:** to run CHART with your own actions, produce a file in
  this format (from any tool) and set `CHART_ACTIONS_URL`. To reuse the
  publisher with your own Airtable base, copy the base's structure and set
  `AIRTABLE_BASE_ID`.

## What is stored where on S3

Bucket `chart-actions-repository` (`eu-north-1`), private: Block Public
Access is on, versions are kept for 90 days, and only the host's instance
role reads it and only the publisher's role writes it
(`infra/aws/terraform`). The publisher's `--bucket`, `--region` and
`--prefix` options change where it writes.

| Key | Written | Purpose |
| --- | --- | --- |
| `v1/actions.json` | Last, on each change | The live feed (`Cache-Control: max-age=300`) |
| `v1/archive/<published_at>.json` | Before the live file | Every version published, for audit or rollback |
| `v1/images/<attachment id>.<ext>` | First | Copies of Airtable images |
| `v1/documents/<attachment id>.pdf` | First | Copies of Airtable PDFs, with `<attachment id>-preview.<ext>` first pages |

`v1` is the feed's schema version. A future, incompatible format would be
published beside it under `v2/`, so existing installs keep working.

**Rolling back:** copy an archive file over `v1/actions.json`.

## One-time setup

Replace `<ACCOUNT_ID>` below with the AWS account number (top right of the
AWS console). Every step can be done in the console or with the AWS CLI.

### 1. Create the bucket

```bash
aws s3api create-bucket --bucket chart-actions-repository --region eu-north-1 \
  --create-bucket-configuration LocationConstraint=eu-north-1
```

In the console: **S3 → Create bucket**, name `chart-actions-repository`,
region **Europe (Stockholm) eu-north-1**, keep **ACLs disabled**, defaults
for the rest.

### 2. Keep it private and let the host read it

The actions are public content, but the bucket is not a public endpoint:
the app serves the feed, so nothing on S3 needs anonymous access. The
Terraform root in `infra/aws/terraform` sets this up (Block Public Access,
versioning, a TLS-only bucket policy, and read access for the host's
instance role on `v1/*`). By hand, the equivalent is:

```bash
aws s3api put-public-access-block --bucket chart-actions-repository \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket chart-actions-repository \
  --versioning-configuration Status=Enabled
```

and an IAM policy on the server's role allowing `s3:GetObject` on
`arn:aws:s3:::chart-actions-repository/v1/*` and `s3:ListBucket` on the
bucket. Versioning keeps every overwritten `actions.json` even if the
archive copy is deleted.

### 3. Let GitHub sign in to AWS without stored keys

Skip this if the account already has the GitHub provider (**IAM → Identity
providers** lists `token.actions.githubusercontent.com`).

```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
```

In the console: **IAM → Identity providers → Add provider → OpenID
Connect**, URL `https://token.actions.githubusercontent.com`, audience
`sts.amazonaws.com`.

### 4. Create the role the workflow uses

Trust policy: only workflows in this repository may assume the role.
Save it as `trust.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Federated": "arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"},
      "StringLike": {"token.actions.githubusercontent.com:sub": "repo:CHART-Scope/CHART:*"}
    }
  }]
}
```

Permissions: write files under `v1/` in this bucket only. Save it as
`publish.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "s3:PutObject",
    "Resource": "arn:aws:s3:::chart-actions-repository/v1/*"
  }]
}
```

```bash
aws iam create-role --role-name chart-actions-publisher \
  --assume-role-policy-document file://trust.json
aws iam put-role-policy --role-name chart-actions-publisher \
  --policy-name publish-action-repository --policy-document file://publish.json
aws iam get-role --role-name chart-actions-publisher --query Role.Arn --output text
```

In the console: **IAM → Roles → Create role → Web identity**, provider
`token.actions.githubusercontent.com`, audience `sts.amazonaws.com`. Then
add the permission policy above as an inline policy, and edit the trust
policy to match `trust.json`.

### 5. Configure GitHub

```bash
gh secret set AIRTABLE_TOKEN --repo CHART-Scope/CHART          # paste the token when asked
gh variable set AWS_ACTIONS_PUBLISH_ROLE_ARN --repo CHART-Scope/CHART \
  --body arn:aws:iam::<ACCOUNT_ID>:role/chart-actions-publisher
```

### 6. Publish and check

```bash
gh workflow run publish-actions.yml --repo CHART-Scope/CHART
gh run watch --repo CHART-Scope/CHART      # pick the Publish actions run
aws s3 cp s3://chart-actions-repository/v1/actions.json - | head -c 300
```

The deployed app picks the feed up within 5 minutes, with no redeploy. The
deployment points `CHART_ACTIONS_URL` at this object
(`infra/aws/docker-compose.yml`); `GET /actions` reports `source: feed`
once it has been read.

### Optional: publish the moment a row is published

In Airtable, add an automation:

- **Trigger:** "When record matches conditions", Status is Published, on
  each of the three tables.
- **Action:** "Run script". The script `POST`s to
  `https://api.github.com/repos/CHART-Scope/CHART/dispatches` with body
  `{"event_type": "publish-actions"}`.
- **Credentials:** a GitHub fine-grained token with **Contents: read and
  write** on this repository only, stored as an Airtable automation secret.

Without the automation, the hourly run picks changes up.
