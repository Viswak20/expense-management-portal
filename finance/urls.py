from django.urls import path

from . import views

urlpatterns = [
    # Pages
    path("finance/verification/", views.verification_page, name="finance_verification"),
    path("finance/payments/", views.payments_page, name="finance_payments"),

    # API (JSON)
    path("api/finance/verification/", views.api_verification, name="api_finance_verification"),
    path("api/finance/<int:pk>/verify/", views.api_verify, name="api_finance_verify"),
    path("api/finance/payments/", views.api_payments, name="api_finance_payments"),
    path("api/finance/<int:pk>/pay/", views.api_pay, name="api_finance_pay"),
]
