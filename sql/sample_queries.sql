-- Sample queries (Spark SQL / lakehouse SQL analytics endpoint).
-- Adjust schema names if you changed BRONZE_SCHEMA / SILVER_SCHEMA / TABLE_PREFIX.
-- 1. Changes from the last 30 days, most severe first
SELECT detected_ts, severity, change_type, title, setting_name, tenant_setting_group, changed_fields, old_enabled, new_enabled
FROM silver.fabric_tenant_settings_changes
WHERE is_baseline = false
  AND detected_ts >= date_sub(current_date(), 30)
ORDER BY detected_ts DESC, CASE severity WHEN 'HIGH' THEN 0 WHEN 'MEDIUM' THEN 1 ELSE 2 END;
-- 2. Settings that Microsoft added after the baseline
SELECT setting_name, title, tenant_setting_group, enabled, first_seen_ts
FROM silver.fabric_tenant_settings_current
WHERE first_seen_ts > (SELECT MIN(first_seen_ts) FROM silver.fabric_tenant_settings_current)
ORDER BY first_seen_ts DESC;
-- 3. Settings currently enabled for the whole organisation
SELECT setting_name, title, tenant_setting_group, last_changed_ts
FROM silver.fabric_tenant_settings_current
WHERE enabled = true
  AND enabled_security_groups = '[]'
ORDER BY tenant_setting_group, title;
-- 4. Full history of one setting
SELECT detected_ts, change_type, severity, changed_fields, old_config_json, new_config_json
FROM silver.fabric_tenant_settings_changes
WHERE setting_name = 'CertifyDatasets'
ORDER BY detected_ts;
-- 5. Settings delegated to capacity, domain or workspace admins
SELECT setting_name, title, delegate_to_capacity, delegate_to_domain, delegate_to_workspace
FROM silver.fabric_tenant_settings_current
WHERE delegate_to_capacity = true
   OR delegate_to_domain = true
   OR delegate_to_workspace = true
ORDER BY title;
-- 6. Run history (one row per run)
SELECT run_id, snapshot_ts, setting_count, page_count
FROM bronze.fabric_tenant_settings_raw
ORDER BY snapshot_ts DESC
LIMIT 50;
