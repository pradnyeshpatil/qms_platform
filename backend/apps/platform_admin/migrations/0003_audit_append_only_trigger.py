"""Same guarantee as audit_activitylog: UPDATE / DELETE on the platform audit log fail at the database level."""
from django.db import migrations

CREATE = """
CREATE FUNCTION platform_admin_auditlog_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'platform_admin_platformauditlog is append-only (% blocked)', TG_OP;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER platform_admin_auditlog_no_change
    BEFORE UPDATE OR DELETE ON platform_admin_platformauditlog
    FOR EACH ROW EXECUTE FUNCTION platform_admin_auditlog_append_only();
"""
DROP = """
DROP TRIGGER IF EXISTS platform_admin_auditlog_no_change ON platform_admin_platformauditlog;
DROP FUNCTION IF EXISTS platform_admin_auditlog_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0002_initial")]
    operations = [migrations.RunSQL(CREATE, DROP)]
