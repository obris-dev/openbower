from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .service import TelemetryService


class AnalyticsConfigView(APIView):
    """GET /v1/telemetry/config: whether the signed-in browser sends usage
    analytics, and as whom (`AnalyticsConfig`). The web loads nothing
    until this says so."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        config = TelemetryService.Global.analytics_config(user_id=request.user.id, email=request.user.email)
        return Response(config.model_dump(mode="json"))
