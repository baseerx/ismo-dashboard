"""Who may see the organization-wide dashboard stats.

Superusers always may. Other people may when their ERP id is listed in
settings.ORG_STATS_VIEWER_ERP_IDS. Everyone else sees only their own section.
"""

from django.conf import settings


def can_view_org_stats(is_superuser, erpid) -> bool:
    """True when this person may switch the dashboard to the whole organization."""
    if is_superuser:
        return True
    if erpid is None:
        return False
    allowed = {str(erp).strip() for erp in getattr(settings, "ORG_STATS_VIEWER_ERP_IDS", [])}
    return str(erpid).strip() in allowed
