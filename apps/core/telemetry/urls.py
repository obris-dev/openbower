from openbower_kernel.urls import api_path

from . import views

urlpatterns = [
    api_path("config", views.AnalyticsConfigView.as_view(), name="telemetry_config"),
]
