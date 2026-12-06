-- =============================================================================
-- Fabric Tenant Settings Tracker - sample queries
-- Dialect : Spark SQL (e.g. a %%sql cell in a PySpark notebook)
--           For the SQL analytics endpoint (T-SQL) change:
--             true / false                -> 1 / 0
--             date_sub(current_date(), n) -> DATEADD(DAY, -n, CAST(GETDATE() AS date))
--             ... LIMIT n                 -> SELECT TOP n ...
-- Tables  : bronze.fabric_tenant_settings_raw
--           silver.fabric_tenant_settings_current
--           silver.fabric_tenant_settings_changes
-- Adjust the schema names if you changed BRONZE_SCHEMA / SILVER_SCHEMA / TABLE_PREFIX.
-- =============================================================================
--
-- -----------------------------------------------------------------------------
-- 1. Changes in the last 30 days, newest first, most severe first
-- -----------------------------------------------------------------------------
SELECT
    c.detected_ts,
    c.severity,
    c.change_type,
    c.title,
    c.setting_name,
    c.tenant_setting_group,
    c.changed_fields,
    c.old_enabled,
    c.new_enabled
FROM silver.fabric_tenant_settings_changes AS c
WHERE c.is_baseline = false
  AND c.detected_ts >= date_sub(current_date(), 30)
ORDER BY
    c.detected_ts DESC,
    CASE c.severity
        WHEN 'HIGH'   THEN 0
        WHEN 'MEDIUM' THEN 1
        ELSE 2
    END;
--
-- -----------------------------------------------------------------------------
-- 2. Settings that appeared after the baseline (new features)
-- -----------------------------------------------------------------------------
SELECT
    s.setting_name,
    s.title,
    s.tenant_setting_group,
    s.enabled,
    s.first_seen_ts
FROM silver.fabric_tenant_settings_current AS s
WHERE s.first_seen_ts > (
        SELECT MIN(b.first_seen_ts)
        FROM silver.fabric_tenant_settings_current AS b
    )
ORDER BY s.first_seen_ts DESC;
--
-- -----------------------------------------------------------------------------
-- 3. Settings currently enabled for the whole organisation
-- -----------------------------------------------------------------------------
SELECT
    s.setting_name,
    s.title,
    s.tenant_setting_group,
    s.last_changed_ts
FROM silver.fabric_tenant_settings_current AS s
WHERE s.enabled = true
  AND s.enabled_security_groups = '[]'
ORDER BY
    s.tenant_setting_group,
    s.title;
--
-- -----------------------------------------------------------------------------
-- 4. Full history of one setting
-- -----------------------------------------------------------------------------
SELECT
    c.detected_ts,
    c.change_type,
    c.severity,
    c.changed_fields,
    c.old_config_json,
    c.new_config_json
FROM silver.fabric_tenant_settings_changes AS c
WHERE c.setting_name = 'CertifyDatasets'
ORDER BY c.detected_ts;
--
-- -----------------------------------------------------------------------------
-- 5. Settings delegated to capacity, domain or workspace admins
-- -----------------------------------------------------------------------------
SELECT
    s.setting_name,
    s.title,
    s.delegate_to_capacity,
    s.delegate_to_domain,
    s.delegate_to_workspace
FROM silver.fabric_tenant_settings_current AS s
WHERE s.delegate_to_capacity = true
   OR s.delegate_to_domain = true
   OR s.delegate_to_workspace = true
ORDER BY s.title;
--
-- -----------------------------------------------------------------------------
-- 6. Run history, one row per run (latest 50)
-- -----------------------------------------------------------------------------
SELECT
    r.run_id,
    r.snapshot_ts,
    r.setting_count,
    r.page_count
FROM bronze.fabric_tenant_settings_raw AS r
ORDER BY r.snapshot_ts DESC
LIMIT 50;
