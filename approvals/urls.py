from django.urls import path

from . import views

urlpatterns = [
    path("approvals/", views.approval_queue, name="approval_queue"),
    path("api/approvals/", views.api_approvals, name="api_approvals"),
    path("api/approvals/<int:pk>/decide/", views.api_decide, name="api_approval_decide"),
]
