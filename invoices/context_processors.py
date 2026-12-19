from django.utils import timezone

from .models import CompanyProfile, Invoice


def sidebar(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    today = timezone.localdate()
    issued = Invoice.objects.filter(status=Invoice.STATUS_ISSUED, balance_due__gt=0)
    return {
        "nav_pending_count": issued.count(),
        "nav_overdue_count": issued.filter(due_date__lt=today).count(),
        "nav_company": CompanyProfile.get(),
    }
