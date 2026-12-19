from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "invoices"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(next_page="invoices:login"), name="logout"),

    path("", views.dashboard, name="dashboard"),

    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/export/", views.invoice_export, name="invoice_export"),
    path("invoices/new/", views.invoice_create, name="invoice_create"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/edit/", views.invoice_edit, name="invoice_edit"),
    path("invoices/<int:pk>/print/", views.invoice_print, name="invoice_print"),
    path("invoices/<int:pk>/<str:action>/", views.invoice_action, name="invoice_action"),

    path("payments/", views.receipt_list, name="receipt_list"),
    path("payments/new/", views.payment_create, name="payment_create"),
    path("receipts/<int:pk>/", views.receipt_detail, name="receipt_detail"),
    path("receipts/<int:pk>/delete/", views.receipt_delete, name="receipt_delete"),

    path("customers/", views.customer_list, name="customer_list"),
    path("customers/new/", views.customer_form, name="customer_create"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("customers/<int:pk>/edit/", views.customer_form, name="customer_edit"),
    path("customers/<int:pk>/delete/", views.customer_delete, name="customer_delete"),

    path("reports/", views.reports, name="reports"),
    path("settings/", views.company_settings, name="settings"),
]
