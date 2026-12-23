from django.db import models
from django.utils import timezone
# Create your models here.

class LeaveModel(models.Model):
    employee_id = models.IntegerField(default=0)
    erp_id = models.IntegerField(default=0)  # Assuming erp_id is an integer, adjust as necessary
    head_erpid = models.IntegerField(default=0)  # Assuming erp_id is an integer, adjust as necessary
    leave_type = models.CharField(max_length=50, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    # The hours away on a short leave, which is a single date. Null for every
    # other leave type.
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    total_days = models.IntegerField(default=0)
    reason = models.TextField(null=True, blank=True)
    approved_by = models.TextField(null=True, blank=True)
    entry_made_by = models.IntegerField(default=0)
    status = models.CharField(max_length=20, default='pending')  # e.g., Pending, Approved, Rejected
    created_at = models.DateTimeField(default=timezone.now)

    # Supporting document for medical / sick leave. Stored under a generated
    # name rather than the uploaded one: these are medical records, and the
    # original filename often carries the patient's name.
    attachment = models.FileField(
        upload_to='leave_attachments/%Y/%m/',
        null=True,
        blank=True,
    )
    # The name the employee uploaded, kept for display only.
    attachment_original_name = models.CharField(
        max_length=255, null=True, blank=True
    )

    # The approver's remarks, required when a leave is approved or rejected,
    # and who decided it when. Empty on leaves decided before remarks existed.
    remarks = models.TextField(null=True, blank=True)
    decided_by = models.IntegerField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'leaves'


class LeaveActionLog(models.Model):
    """One step in a leave's journey, for the Track view.

    applied:   actor applied (or entered it for the employee); to = approver.
    forwarded: actor (the approver at the time) sent it on; from -> to.
    approved / rejected: actor decided it, with remarks.
    cancelled: actor (the employee, whoever entered it, or the leave
               administrator) withdrew it while still pending.

    Leaves applied before this log existed have no rows; the Track view fills
    in what it can from the leave itself.
    """

    APPLIED, FORWARDED, APPROVED, REJECTED = "applied", "forwarded", "approved", "rejected"
    CANCELLED = "cancelled"

    leave = models.ForeignKey(LeaveModel, on_delete=models.CASCADE, related_name="log")
    action = models.CharField(max_length=20)
    actor_erp_id = models.IntegerField(null=True, blank=True)
    from_erp_id = models.IntegerField(null=True, blank=True)
    to_erp_id = models.IntegerField(null=True, blank=True)
    remarks = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'leave_action_log'
        ordering = ["created_at", "id"]

class LeaveTypeCountModel(models.Model):
    leave_type = models.CharField(max_length=50, null=True, blank=True)
    total_leaves = models.IntegerField(default=0)

    class Meta:
        db_table = 'leave_type_counts'