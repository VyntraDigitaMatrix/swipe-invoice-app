"""
URL configuration for swipeInvoice project.

SwipeDeals Invoicing runs on its own custom dashboard UI (invoices app).
The default Django admin UI is intentionally not exposed.
"""
from django.urls import include, path

urlpatterns = [
    path('', include('invoices.urls')),
]
