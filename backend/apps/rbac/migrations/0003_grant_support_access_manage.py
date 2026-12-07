from django.db import migrations

CODE = "support_access.manage"
DESCRIPTION = "Approve or revoke platform support access to company data"


def grant(apps, schema_editor):
    Permission, Role, RolePermission = (apps.get_model("rbac", n) for n in ("Permission", "Role", "RolePermission"))
    perm, _ = Permission.objects.get_or_create(code=CODE, defaults={"module": "support_access", "description": DESCRIPTION})
    for role in Role.objects.filter(system_key="company_admin"):  # same as the seeded default for new companies
        RolePermission.objects.get_or_create(role=role, permission=perm, defaults={"scope": "all"})


class Migration(migrations.Migration):
    dependencies = [("rbac", "0002_grant_eight_d_reopen")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
