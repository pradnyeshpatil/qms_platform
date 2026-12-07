"""What an agent sees under a grant: a deliberately small, read-only view (header data, no attachments)."""
from rest_framework import serializers

from apps.complaints.models import Complaint
from apps.eight_d_reports.models import EightDReport


class ComplaintRow(serializers.ModelSerializer):
    customer = serializers.CharField(source="customer.name")
    status = serializers.CharField(source="status.name")

    class Meta:
        model = Complaint
        fields = ["id", "number", "title", "customer", "status", "severity", "due_date", "created_at"]


class ComplaintDetail(ComplaintRow):
    owner = serializers.SerializerMethodField()

    class Meta(ComplaintRow.Meta):
        fields = ComplaintRow.Meta.fields + [
            "description", "product_name", "part_number", "batch_number", "quantity_affected", "source",
            "reported_date", "closure_comment", "closed_at", "owner",
        ]

    def get_owner(self, obj):
        return obj.owner.display_name if obj.owner_id else None


class EightDRow(serializers.ModelSerializer):
    complaint_number = serializers.CharField(source="complaint.number")

    class Meta:
        model = EightDReport
        fields = ["id", "number", "title", "status", "revision", "complaint_number", "opened_date",
                  "target_close_date", "created_at"]


class EightDDetail(EightDRow):
    sections = serializers.SerializerMethodField()

    class Meta(EightDRow.Meta):
        fields = EightDRow.Meta.fields + ["submitted_at", "closed_at", "custom_data", "sections"]

    def get_sections(self, obj):
        return [{"code": s.code, "status": s.status} for s in obj.sections.order_by("code")]
