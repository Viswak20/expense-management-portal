from django.urls import path

from . import views

urlpatterns = [
    path("reports/", views.report_page, name="report_index"),
    path("api/reports/", views.api_reports, name="api_reports"),
    path("api/reports/export/", views.api_export, name="api_reports_export"),
]
