from django.urls import path

from . import views

urlpatterns = [
    # Pages
    path("expenses/", views.expense_list, name="expense_list"),
    path("expenses/new/", views.expense_new, name="expense_new"),
    path("expenses/<int:pk>/", views.expense_detail, name="expense_detail"),
    path("expenses/<int:pk>/respond/", views.expense_respond, name="expense_respond"),

    # API (JSON)
    path("api/expenses/", views.api_expenses, name="api_expenses"),
    path("api/expenses/<int:pk>/", views.api_expense, name="api_expense"),
    path("api/expenses/<int:pk>/respond/", views.api_respond, name="api_expense_respond"),
]
