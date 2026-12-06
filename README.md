# Fabric Tenant Settings Tracker

Know when Microsoft adds or changes a **Microsoft Fabric tenant setting**, without checking the admin portal by hand.

New features often arrive in the admin portal as new tenant settings, sometimes **enabled for the whole organisation by default**. No audit event is written for those, because no admin changed anything. This project snapshots every tenant setting on a schedule, compares each snapshot with the previous one, keeps a full change history in a lakehouse, and emails you when something changes.

```mermaid
flowchart LR
    A[Fabric pipeline<br/>schedule] --> B[NB_Tenant_Settings_Monitor<br/>Python notebook]
    KV[(Azure Key Vault<br/>SPN credentials)] --> B
    B -->|GET /v1/admin/tenantsettings| API[Fabric Admin API]
    B --> R[(bronze: raw)]
    B --> C[(silver: current)]
    B --> L[(silver: changes)]
    B -->|exit value| D{alert_count > 0}
    D -->|yes| E[Office 365 Outlook<br/>alert email]
    B -->|failed| F[Failure email + Fail activity]
```

## What you get

- **Change log** of every setting that was **ADDED**, **REMOVED** or **CHANGED**, with the changed fields and the full before/after config.
- **Current state** of every setting, with `first_seen_ts` (when it first appeared in your tenant) and `last_changed_ts`.
- **Raw API responses** from every run, for audit evidence.
- **An alert email** listing the changes, sorted by severity. See [`docs/sample-alert-email.html`](docs/sample-alert-email.html).
- **A failure email**, and the run is still marked **Failed** in Monitoring.

### Severity

| Severity | When |
|---|---|
| **HIGH** | A new setting is enabled for the whole organisation, or an existing setting becomes enabled for the whole organisation |
| **MEDIUM** | A new setting is enabled for specific security groups, or any other functional change (enabled flag, security groups, properties, delegation) |
| **LOW** | A new setting is disabled, a setting is removed, or only its title or group was renamed |

`MIN_ALERT_SEVERITY` controls which changes trigger the email. Every change is logged whatever its severity.

### No false alarms from reordering or renames

- Security groups and properties are sorted before comparing, so a different order from the API is not a change.
- Groups are compared by Entra `graphId`, so renaming a security group is not a change. Names are still stored for display.
- The first run is recorded as a **baseline** (`is_baseline = true`) and sends no email.
- If the API returns zero settings, the run fails instead of logging every setting as removed.

## Repository layout

```
notebooks/
  NB_Tenant_Settings_Monitor.ipynb          # the monitor (Fabric Python notebook)
  NB_Deploy_Tenant_Settings_Pipeline.ipynb  # creates the pipeline + schedule via REST API
pipeline/
  pipeline-content.json                     # pipeline definition with placeholders (for reference / manual import)
sql/
  sample_queries.sql                        # queries over the output tables
docs/
  sample-alert-email.html                   # what the alert email looks like
tests/                                      # pytest suite: runs both notebooks locally with mocks
```

## Prerequisites

1. **A service principal for the admin API**
   - An Entra app registration with a client secret. Don't add Power BI or Fabric API permissions that require admin consent to it; such permissions break admin API calls made as a service principal.
   - Add it to a security group.
   - In the Fabric admin portal (**Tenant settings**), allow that group in:
     - **Developer settings → Service principals can use Fabric APIs**
     - **Admin API settings → Service principals can access read-only admin APIs**
2. **Azure Key Vault**: store the tenant ID, client ID and client secret as three secrets. The identity that runs the pipeline needs to read secrets (for example the *Key Vault Secrets User* role).
3. **A lakehouse**: schema-enabled is recommended. The notebook creates the tables.
4. **Optional, for email**: an **Office 365 Outlook** connection, created under **Settings → Manage connections and gateways**.

> The service principal is used only for the admin API call. The notebook reads Key Vault and writes to OneLake as the identity that runs the pipeline, which is the user who last modified it.

## Setup

1. **Import both notebooks** into a workspace: **Import → Notebook → From this computer**. Keep the names, because the deploy notebook looks the monitor up as `NB_Tenant_Settings_Monitor`. Both are **Python** notebooks, not PySpark.
   The monitor writes through an explicit `abfss://` path, so it doesn't need a default lakehouse attached.
2. **Open `NB_Deploy_Tenant_Settings_Pipeline`** and fill in the parameter cell:
   - `WORKSPACE_ID`: where the notebook and the pipeline live.
   - `NB_PARAMS`: your Key Vault URL, secret names, lakehouse workspace and lakehouse ID.
   - `OUTLOOK_CONNECTION_ID` and `ALERT_RECIPIENTS`: to get emails.
   - `SCHEDULE_TIMES` and `SCHEDULE_TIMEZONE`: a Windows time zone ID such as `Arab Standard Time` or `GMT Standard Time`.
3. **Run the deploy notebook.** It creates **PL_Fabric_Tenant_Settings_Monitor** and a daily schedule. Re-running it updates the pipeline and never adds a second schedule.
4. **Run the pipeline once manually.** This first run is the baseline and sends no email.
5. **Test the alert path:** delete one row from `silver.fabric_tenant_settings_current` and run again. That setting comes back as **ADDED** and you should receive the email.

To build the pipeline yourself instead, use [`pipeline/pipeline-content.json`](pipeline/pipeline-content.json) and replace the `<...>` placeholders. Paste it in through the pipeline's JSON code view.

## Monitor notebook parameters

| Parameter | Default | Description |
|---|---|---|
| `KEY_VAULT_URL` | | Key Vault URI |
| `SECRET_TENANT_ID` / `SECRET_CLIENT_ID` / `SECRET_CLIENT_SECRET` | `fabric-admin-spn-*` | Secret names |
| `WORKSPACE_ID` / `LAKEHOUSE_ID` | | Target lakehouse (GUIDs) |
| `SCHEMA_ENABLED_LAKEHOUSE` | `True` | `False` writes tables directly under `Tables/` |
| `BRONZE_SCHEMA` / `SILVER_SCHEMA` | `bronze` / `silver` | Schemas for the raw table and the current/changes tables |
| `TABLE_PREFIX` | `fabric_tenant_settings` | Table name prefix |
| `MIN_ALERT_SEVERITY` | `LOW` | `HIGH`, `MEDIUM` or `LOW` |
| `TABLES_ROOT` | empty | Overrides the table root (used by the tests). Leave empty in Fabric |

## Output tables

**`bronze.fabric_tenant_settings_raw`** (append): `run_id`, `snapshot_ts`, `api_url`, `setting_count`, `page_count`, `raw_json`

**`silver.fabric_tenant_settings_current`** (overwrite): `setting_name`, `title`, `tenant_setting_group`, `enabled`, `can_specify_security_groups`, `enabled_security_groups` (JSON), `excluded_security_groups` (JSON), `properties` (JSON), `delegate_to_capacity`, `delegate_to_domain`, `delegate_to_workspace`, `config_hash`, `config_json`, `first_seen_ts`, `last_changed_ts`, `snapshot_ts`, `run_id`

**`silver.fabric_tenant_settings_changes`** (append): `change_id`, `run_id`, `detected_ts`, `change_type`, `severity`, `setting_name`, `title`, `tenant_setting_group`, `changed_fields`, `old_enabled`, `new_enabled`, `old_config_json`, `new_config_json`, `is_baseline`

See [`sql/sample_queries.sql`](sql/sample_queries.sql) for example queries.

## Notebook exit value

The pipeline branches on this JSON:

```json
{
  "run_id": "…",
  "snapshot_ts": "2026-12-06T04:00:00+00:00",
  "is_baseline": false,
  "setting_count": 183,
  "change_count": 2,
  "alert_count": 2,
  "high_count": 1,
  "email_subject": "[Fabric tenant settings] 2 change(s) detected - 1 HIGH",
  "email_html": "<div>…</div>"
}
```

## Notes and limitations

- **Who made a change:** this tool records *what* changed, not *who* changed it. When an admin changes a setting in the portal, the Fabric activity log records an `UpdatedAdminFeatureSwitch` event. Join that event to a `CHANGED` row on time. Settings that Microsoft adds have no such event, which is the gap this project fills.
- **API limit:** the endpoint allows 25 requests per minute. One run makes one request per page, and the notebook honours `Retry-After`.
- **Retries:** the notebook activity retries once. If a run fails after writing the change log but before writing the current state, the next run logs the same changes again. That's a duplicate, not a missed change. This is deliberate.
- **Raw table growth:** the raw table keeps everything. Add your own retention (for example a periodic `DELETE … WHERE snapshot_ts < …`) if you need one.
- **Office 365 Outlook activity:** subject and body are stored as plain strings with inline expressions (`@variables(...)`, `<p>@{...}</p>`). Expression objects render as `[object Object]` in this activity.

## Running the tests locally

```bash
pip install -r requirements-dev.txt
pytest -q tests
```

The tests run both notebooks cell by cell. `notebookutils`, the Fabric REST API and OneLake are mocked, and tables are written to a temporary folder with `deltalake`.

## Contributing

Issues and pull requests are welcome. Please run the tests before opening a PR. Never commit tenant output: the raw table contains security group names and IDs.

## License

[MIT](LICENSE) © Muhammad Samy
