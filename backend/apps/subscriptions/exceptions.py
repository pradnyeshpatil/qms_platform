from rest_framework import status
from rest_framework.exceptions import APIException


class PlanLimitReached(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "plan_limit_reached"
    default_detail = "Your plan's limit has been reached."

    def __init__(self, detail=None):
        super().__init__({"detail": detail or self.default_detail, "code": self.default_code})


class FeatureNotInPlan(PlanLimitReached):
    default_code = "feature_not_in_plan"
    default_detail = "This feature is not included in your plan."


class SubscriptionReadOnly(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "subscription_read_only"

    def __init__(self):
        super().__init__({"detail": "Your subscription has ended: the workspace is read-only. Contact support or your "
                                    "administrator to renew.", "code": self.default_code})
