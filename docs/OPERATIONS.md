# EXILENS operations guide

Detailed reference for operators running EXILENS. Start with the [README](../README.md)
for the product overview and quick start.

## Contents

- [Company workspaces](#company-workspaces)
- [Operating the monitored workspaces](#operating-the-monitored-workspaces)
- [Workspace sources: GitHub and Reddit](#workspace-sources-github-and-reddit)
- [Importing asset priorities](#importing-asset-priorities)
- [Source intake](#source-intake)
- [Finding attribution](#finding-attribution)
- [Evidence, privacy and optional enterprise integrations](#evidence-privacy-and-optional-enterprise-integrations)

## Company workspaces

Open the web app and choose **Create a workspace**. Each registration creates an independent workspace and its owner. Owners add domain, email, IP and key-label assets, change their business priority, and create analyst accounts that can review findings. Use labels only for key identifiers. Company names are display labels. Access is based on account membership.

For a domain, publish the exact TXT name and value shown in its asset panel, then choose **Verify DNS**. DNS propagation may take time. Only one workspace can verify an exact domain. The verification records control at the time of the check. Business priority is separate from the existing finding risk score.

After verification the owner can load synthetic examples. Operators can run `python run_scan.py --pastes --asset-id ID` or `--telegram --asset-id ID` with source settings configured for the intended workspace. Workspace scans never use the shared webhook. Rows, graphs and CSV are derived from the signed-in account's workspace.

## Operating the monitored workspaces

Use a dedicated operator configuration for the worker. Start with `backend/monitor.example.json`,
copy it to `monitor.local.json`, and replace the example company IDs, verified domain
asset IDs and source locations. Remove sample monitors and notification channels you
do not use. Configure the referenced credential environment variables locally.
The admin console shows company and asset IDs. A monitor belongs to one verified domain
and its company. The web service and worker must point at the same DATABASE_URL.

    python monitor.py --config monitor.local.json --once
    python monitor.py --config monitor.local.json

The first command checks due sources once and processes pending notifications. The
second polls every 30 seconds. Run a single worker for a given Telethon session and
complete its interactive login before unattended operation. Due critical domains go
first (5 minutes), then high (15 minutes), medium (1 hour) and low (6 hours). Changing
a priority changes its next eligibility. Failed checks retry with backoff. Database
leases recover abandoned work after one hour. Keep the worker running for alerts.

**GitHub.** Configure an authorized owner/repository and a token with read access to
its secret-scanning alerts. The collector reads open alert metadata with
`hide_secret=true`. Optional repository file paths use the Contents API and also
require read access to repository contents. Files are checked against scoped
indicators and registered line fingerprints. API availability depends on repository
settings and permissions. [GitHub endpoint documentation](https://docs.github.com/en/rest/secret-scanning/secret-scanning#list-secret-scanning-alerts-for-a-repository)

**Forums.** Supply the final public HTTPS RSS/Atom URL on port 443. Use a fully
qualified DNS name or a public unicast IP literal and omit user information and
fragments. The web app resolves names on save. Each worker or check-now fetch
independently queries both A and AAAA with a four-second DNS budget, rejects the entire answer if any address is
ineligible, then connects directly to an approved address. The original host
remains the TLS certificate identity. These requests bypass environment proxies,
require a trusted certificate and do not follow redirects. Provide identity or gzip
content within 2 MB. Ensure direct outbound HTTPS and DNS work on both hosts.
Existing saved rows are retained. If a check fails, disable or replace the source
with its approved public final URL and check the source history before re-enabling.
Only entries present in the supplied feed are inspected. Paste monitoring still requires explicit supported raw URLs.
Telegram searches for the monitored domain inside configured public channels.
Encoding and lookalike analysis runs on retrieved material.

### Automatic source discovery

Add an optional `discovery` block to the worker configuration. Replace the workspace
IDs and hostnames with the intended workspaces and approved public forums.

```json
{
  "discovery": {
    "companies": [12],
    "forum_hosts": ["forum.example"],
    "telegram": true,
    "darkweb_feed": {
      "url": "https://provider.example/exposure-events",
      "token_env": "EXILENS_INTELLIGENCE_FEED_TOKEN"
    }
  }
}
```

The worker creates discovery jobs for every DNS-verified domain in the selected
workspaces. Brave discovery stores matching source URLs and requires a plan
that permits this use. Once Brave grants storage rights, set
`BRAVE_SEARCH_STORAGE_ALLOWED=1` and configure the approved plan's
`BRAVE_SEARCH_API_KEY` on the worker. For GitHub Actions, use a repository
variable for the storage setting and a repository secret for the API key.
The worker searches approved forum hosts and indexed public Telegram posts,
with up to ten results per search. Index coverage varies. Configured Telegram
channels and RSS/Atom feeds keep their existing direct monitoring schedules.
[Brave storage rights FAQ](https://api-dashboard.search.brave.com/documentation/resources/help-feedback)

The optional dark web intelligence feed is an HTTPS endpoint supplied by your
authorized provider or adapter. It receives a `domain` query parameter and
returns `{"items":[{"id":"stable-event-id","domain":"verified.example"}]}`, with
at most 100 redacted events per response. Configure a bearer token in the worker
if the provider requires one. EXILENS checks that each event matches the verified
domain and stores a hashed reference.

Discovery runs at most hourly for High and Critical assets and follows the
regular interval for other assets. Results appear in **Findings** as unverified
mentions. Check **Sources → Source ingestion** for failed and successful runs.
[Brave Web Search documentation](https://api-dashboard.search.brave.com/app/documentation/web-search)

**Detection.** Add an IP, Secret SHA-256 or Document SHA-256 to the workspace registry
to recognize it in observed material. Use SHA-256 of the exact UTF-8 credential value
or of one trimmed document/source line. A labeled credential assignment near the
domain produces a redacted marker. A matching registered fingerprint provides
stronger evidence. Detection normalizes URL encoding, NFKC Unicode and bounded
printable Base64 segments. Lookalike checks flag selected Latin/Greek/Cyrillic
confusables and single edits to the monitored name in observed hostnames.

**Investigation.** The web app groups matching indicator hashes across source types.
Select finding IDs as case evidence, assign a workspace member, record a status and
add investigation notes. Later changes preserve the timeline. On a rejected finding,
the reviewer can suppress or re-enable future matches of the same indicator on the
same source type and asset. Existing evidence is retained.

**Jira Cloud.** Configure `EXILENS_JIRA_ROUTES` in the web and worker services, keyed
by EXILENS workspace ID. For example:

```json
{"12":{"site":"https://team.atlassian.net","project":"SEC","issue_type_id":"10001",
       "email_env":"EXILENS_JIRA_EMAIL","token_env":"EXILENS_JIRA_TOKEN"}}
```

Set the referenced Jira account email and API token as service secrets. Give the
account permission to browse the project and create issues of the configured
type. The Jira create screen must accept labels and description alongside
project, issue type and summary, with defaults for any other required fields.
For a scoped API token, set `cloud_id` in the route to the Cloud ID of the same
Jira site and grant `read:jira-work` and `write:jira-work`.
Workspace members can open an incident and choose **Create Jira ticket**.
The ticket contains the EXILENS incident number and a reference label. Titles,
notes and evidence stay inside EXILENS.

If Jira's response is inconclusive, EXILENS shows the reference label in the
incident. Search for it in Jira and use **Link Jira ticket** to verify and save
the matching key. This prevents another create request for an incident whose
first ticket may already exist. [Jira Cloud create issue documentation](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-post)

**Alerts.** Eligible high-priority exposures open an incident and queue alerts.
High-priority findings can also queue an alert when an analyst confirms attribution
or when a public email or credential marker has high risk and a TCS of at least 65.
These priority alerts ask for review. Only configured destinations for the
finding's company are dispatched.
The worker supports HTTPS webhook, Telegram Bot API and SMTP over TLS. Rejected
findings are skipped before dispatch. Failed sends retry with backoff. Delivery
is at least once after a crash between sending and acknowledgement. Webhooks receive
a stable event ID. A channel with no destination for the workspace records the alert as
Suppressed; a channel configured later receives alerts for new findings.

After pairing a private chat, the workspace owner can choose **Alerts → Send
Telegram test**. The worker sends a fixed test message to the paired chat and
the web app shows its status. The test needs no monitored domain or finding.

**Reports.** Apply risk, source, attribution and UTC date filters. Choose
**Prepare PDF report** or download the masked CSV. Both exports use the filtered
workspace findings. The incident timeline stays inside the workspace.

## Explicit public paste monitoring (optional)

Edit `.env` and set URLs **you are authorized to retrieve**, for example:

```ini
PASTE_URLS=https://pastebin.com/raw/REPLACE_WITH_VALID_ID,https://rentry.co/raw/replace-with-valid-id
```

Then:

```bash
python run_scan.py --pastes
```

This command **does not discover paste URLs** and doesn't scrape private or authenticated content. Pastebin or Rentry may throttle or block automated requests; use controlled samples and follow service policies.

## Telegram collector (optional)

Get your own `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from <https://my.telegram.org>. Set:

```ini
TELEGRAM_API_ID=123456
TELEGRAM_API_HASH=YOUR_OWN_API_HASH
TELEGRAM_CHANNELS=public_channel_username,another_public_username
```

Run **in a terminal**:

```bash
python run_scan.py --telegram
```

The first Telethon run may request phone and a login code. Store the `.sessions/` folder privately. This searches **the monitored domain within the named public channels**, not globally, and only when permitted by platform rules.

## Operator webhook (optional)

Set `WEBHOOK_URL` to a trusted HTTPS endpoint accepting a JSON body with `text`, then scan again with new findings. Only new HIGH alerts are delivered; raw content is not sent. Slack-compatible hooks are straightforward; other services may need payload adaptation.

## Workspace sources: GitHub and Reddit

Owners add sources in **Sources → Scheduled sources** for a verified domain and can run
any of them immediately with **Check now**. The worker (`monitor.py`) picks up enabled
sources automatically on the priority schedule.

| Source type | Address format | Notes |
| --- | --- | --- |
| Raw paste | `https://pastebin.com/raw/ID` | Pastebin, Rentry and paste.rs raw paths only |
| Public Telegram channel | `channel_username` | Requires the operator's Telethon session |
| Forum RSS/Atom feed | `https://forum.example/feed.xml` | Only entries present in the feed are read |
| Public GitHub repository | `owner/repository` | Reads up to 25 small text files at the latest default-branch commit. `.env` files are checked first; `tests/`, `examples/` and `fixtures/` are marked as test context. Set `GITHUB_TOKEN` to raise the API rate limit. |
| Reddit | `subreddit` or `*` | Searches the newest 25 posts quoting the domain. `*` searches all of Reddit and keeps only public communities. Needs `REDDIT_USER_AGENT` plus `REDDIT_ACCESS_TOKEN`, or the refresh-token trio `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_REFRESH_TOKEN`. |

Raw file and post bodies are never stored; only masked indicators, hashes and evidence metadata are kept.

## Importing asset priorities

Owners can change many business priorities at once in **Assets → Import priorities from a
policy file**. The file must name explicit asset IDs (shown in the asset table):

```csv
asset_id,priority
12,Critical
15,High
```

A text-based PDF is also accepted when it contains lines such as `Asset ID 12: Critical`
(up to 20 pages, 500 rules, 1 MB). EXILENS shows a preview of every change and applies it
only after confirmation; IDs outside the workspace reject the whole file.

## Source intake

Operators select a verified workspace domain (its ID is shown in the asset panel)
and a permitted public source. The source options are repeatable and override
the corresponding environment list for that invocation.

    python run_scan.py --telegram --asset-id 12 --channel CHANNEL_USERNAME
    python run_scan.py --pastes --asset-id 12 --paste-url https://pastebin.com/raw/PASTE_ID

Telegram uses the existing Telethon account setup. Its first check reads up to 50
matching messages per channel. Subsequent checks catch up to the last successful
message ID and revisit the latest 50 matches for edits. Paste checks read only
the specified raw URLs. In the web app, open **Source ingestion**
to view the latest checks and distinct matching content versions for the signed-in
workspace. Re-reading identical content creates no additional version or finding.
A changed matching body produces another content digest. Raw bodies are discarded.
Failed checks and successful checks with zero new findings appear separately.

## Finding attribution

Open **Review finding attribution** in the finding drawer. Owners and analysts can
confirm or reject a finding's association with their workspace, or request more
evidence. Record the reason for each decision. Earlier decisions, reviewer and
time remain visible to workspace members. CSV includes scores, reasons for the
scores and attribution status. Free-text review notes stay inside the workspace.

BPS maps the applicable asset or category priority to 25/50/75/100. TCS is an ordinal
evidence score for the first recorded sighting. A domain mention starts at 10
and a scoped email at 40; document context adds 20, credential wording 15,
and multiple indicator types 10. The table sorts by BPS then TCS. These
heuristic weights are not calibrated probabilities. Confirming attribution
records the analyst's judgment about the association, not a confirmed breach.

## Evidence, privacy and optional enterprise integrations

The finding view shows independent attribution, exposure, visibility, validity,
environment, TCS and BPS. A DNS proof establishes domain control at verification
time. It does not confirm ownership of every reference found outside that domain.
Previous observations without recorded visibility remain unknown until re-observed.
A stale first-sighting risk grade is retained for compatibility; escalation uses the
current exposure decision. An inactive credential can still have a historical exposure.

Owners configure category priorities and time-limited, owner-declared asset relationships
in **Exposure policies and asset relationships**. Relationships carry a source reference
and expiry; they are context for reviewers, not automatic proof of control. An exact
registered asset takes priority over category policy, which takes priority over the
monitoring domain. Specify an optional `category` on a monitor to use that category's
priority for scheduling. A likely or confirmed exposure with BPS at least 75 can open
an investigation and enqueue notifications, except for demo data or known inactive
credentials. Changed visibility and provider validity generate new evidence versions.
The worker rechecks current eligibility before dispatch. Dismissal of weak recurrences
expires after 30 days. Equal-score records and public mentions still permit manual review.

### Local matching

Use an observation ID and the identical observed UTF-8 text, obtained independently
through an authorized source. The web app displays the observation's SHA-256 digest.
On the customer machine, prepare a local JSON inventory such as
`{"local_secret":["SYNTHETIC-EXAMPLE"],"local_record":["CUSTOMER-EXAMPLE"]}`.
Use independently generated random keys of at least 32 bytes each, represented in hex.
Keep EXILENS_LOCAL_MATCH_KEY only on the customer machine. Provision a separate
EXILENS_RECEIPT_KEY_<company ID> to the customer machine and the trusted importing
operator. This second key authenticates the receipt. Match keys are never uploaded.

    python private_match.py match --company 1 --observation 123 --text observed.txt --inventory inventory.json --receipts receipts.json
    python private_match.py import --company 1 --receipts receipts.json

Transfer only the receipts to the server. They expire in 24 hours and bind to the
tenant, observation ID and original text digest. Re-import is idempotent. Matching
uses exact UTF-8 lines and supported tokens; formatting or encoding differences can
prevent a match. Low-entropy customer IDs can coincide and yield only likely exposure.
No match can be made for content outside the configured source coverage. The shared
receipt key authenticates a trusted customer installation, not an independent attestor.
The original source collector still processes externally observed text in memory.
Existing voluntary plain-SHA-256 registrations remain available for high-entropy data.

### Optional AI advice

Set EXILENS_AI_ENDPOINT to an approved HTTPS chat-completions endpoint, EXILENS_AI_MODEL
to a supported model, and optionally EXILENS_AI_TOKEN to its credential. Owners must
enable a positive daily request budget. An analyst can request advice for ambiguous
current evidence of medium or higher priority. The only user-message fields are the
enumerated evidence attributes, scores and evidence ID. Text, URLs, identifiers,
review notes and credentials are excluded. Advice is checked against the evidence ID,
cached per workspace and never changes an exposure decision. Unavailable gateways
leave the manual review path open. A failed call consumes a budget slot.

### Read-only SIEM access

The WSGI application app.evidence_api:application supports
GET /v1/findings/{id}/evidence. Initialize the application database and serve the WSGI
application behind TLS using the deployment's WSGI server. Configure EXILENS_API_CLIENTS
as a list such as [{"company":1,"token_env":"CUSTOMER_SIEM_TOKEN"}]. Supply a unique
random bearer token of at least 32 characters in that environment variable. Tenant
scope is derived from the credential. Responses contain assessment and evidence metadata.

Live provider permission checks, HTTPS termination, customer key
provisioning, backup/restore drills, retention and deletion policy, and accuracy
measurement on representative customer data require deployment-specific acceptance.
