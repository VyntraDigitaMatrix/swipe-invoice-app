import csv
import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (CompanyProfileForm, CustomerForm, InvoiceForm, ItemFormSet, LoginForm,
                    PaymentForm)
from .models import (ZERO, CompanyProfile, Customer, Invoice, Payment, default_due_date,
                     financial_year)

PAGE_SIZE = 15


class LoginView(auth_views.LoginView):
    template_name = "invoices/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def _billable():
    return Invoice.objects.exclude(status__in=[Invoice.STATUS_DRAFT, Invoice.STATUS_CANCELLED])


def _sum(qs, field):
    return qs.aggregate(s=Sum(field))["s"] or ZERO


def _month_start(d, back=0):
    idx = d.year * 12 + (d.month - 1) - back
    return date(idx // 12, idx % 12 + 1, 1)


# ------------------------------------------------------------------ dashboard
@login_required
def dashboard(request):
    today = timezone.localdate()
    billable = _billable()
    overdue_qs = billable.filter(balance_due__gt=0, due_date__lt=today)
    month_start = today.replace(day=1)

    months = []
    for back in range(5, -1, -1):
        start = _month_start(today, back)
        end = _month_start(today, back - 1)
        billed = _sum(billable.filter(issue_date__gte=start, issue_date__lt=end), "total")
        collected = _sum(Payment.objects.filter(date__gte=start, date__lt=end), "amount")
        months.append({"label": start.strftime("%b"), "year": start.year,
                       "billed": billed, "collected": collected})
    peak = max([m["billed"] for m in months] + [m["collected"] for m in months] + [Decimal(1)])
    for m in months:
        m["billed_pct"] = round(float(m["billed"] / peak * 100), 1)
        m["collected_pct"] = round(float(m["collected"] / peak * 100), 1)

    status_counts = {"paid": 0, "partial": 0, "unpaid": 0, "overdue": 0}
    for inv in billable.only("total", "amount_paid", "balance_due", "due_date", "status"):
        status_counts[inv.payment_status] = status_counts.get(inv.payment_status, 0) + 1
    total_count = sum(status_counts.values()) or 1

    total_billed = _sum(billable, "total")
    total_collected = _sum(billable, "amount_paid")

    top_due = (Customer.objects
               .filter(invoices__in=billable.filter(balance_due__gt=0))
               .annotate(due=Sum("invoices__balance_due"), n=Count("invoices"))
               .order_by("-due")[:5])

    ctx = {
        "total_billed": total_billed,
        "total_collected": total_collected,
        "outstanding": _sum(billable, "balance_due"),
        "overdue_amount": _sum(overdue_qs, "balance_due"),
        "overdue_count": overdue_qs.count(),
        "invoice_count": billable.count(),
        "draft_count": Invoice.objects.filter(status=Invoice.STATUS_DRAFT).count(),
        "collection_rate": int(total_collected * 100 / total_billed) if total_billed else 0,
        "month_billed": _sum(billable.filter(issue_date__gte=month_start), "total"),
        "month_collected": _sum(Payment.objects.filter(date__gte=month_start), "amount"),
        "months": months,
        "status_counts": status_counts,
        "status_pct": {k: round(v * 100 / total_count, 1) for k, v in status_counts.items()},
        "recent_invoices": Invoice.objects.select_related("customer")[:6],
        "recent_payments": Payment.objects.select_related("invoice", "invoice__customer")[:6],
        "due_soon": billable.filter(balance_due__gt=0, due_date__gte=today,
                                    due_date__lte=today + timedelta(days=7))
                            .select_related("customer").order_by("due_date")[:5],
        "top_due": top_due,
        "fy": financial_year(today),
        "today": today,
    }
    return render(request, "invoices/dashboard.html", ctx)


# ------------------------------------------------------------------ invoices
def _filtered_invoices(request):
    qs = Invoice.objects.select_related("customer")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    customer = request.GET.get("customer", "")
    date_from, date_to = request.GET.get("from"), request.GET.get("to")
    today = timezone.localdate()

    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(customer__name__icontains=q) |
                       Q(customer__company_name__icontains=q) | Q(reference__icontains=q) |
                       Q(items__description__icontains=q)).distinct()
    if customer:
        qs = qs.filter(customer_id=customer)
    if date_from:
        qs = qs.filter(issue_date__gte=date_from)
    if date_to:
        qs = qs.filter(issue_date__lte=date_to)

    issued = Q(status=Invoice.STATUS_ISSUED)
    if status == "paid":
        qs = qs.filter(issued, balance_due__lte=0, total__gt=0)
    elif status == "pending":
        qs = qs.filter(issued, balance_due__gt=0)
    elif status == "partial":
        qs = qs.filter(issued, balance_due__gt=0, amount_paid__gt=0, due_date__gte=today)
    elif status == "unpaid":
        qs = qs.filter(issued, balance_due__gt=0, amount_paid=0, due_date__gte=today)
    elif status == "overdue":
        qs = qs.filter(issued, balance_due__gt=0, due_date__lt=today)
    elif status in ("draft", "cancelled"):
        qs = qs.filter(status=status)
    return qs


@login_required
def invoice_list(request):
    qs = _filtered_invoices(request)
    totals = qs.exclude(status__in=[Invoice.STATUS_DRAFT, Invoice.STATUS_CANCELLED]).aggregate(
        total=Sum("total"), paid=Sum("amount_paid"), due=Sum("balance_due"))
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "invoices/invoice_list.html", {
        "page": page, "totals": totals, "customers": Customer.objects.all(),
        "status": request.GET.get("status", ""), "q": request.GET.get("q", ""),
        "status_tabs": [("", "All"), ("pending", "Pending"), ("overdue", "Overdue"),
                        ("partial", "Partially paid"), ("paid", "Paid"), ("draft", "Drafts"),
                        ("cancelled", "Cancelled")],
    })


@login_required
def invoice_export(request):
    qs = _filtered_invoices(request)
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="swipedeals-invoices-{timezone.localdate()}.csv"'
    w = csv.writer(resp)
    w.writerow(["Invoice No", "Date", "Due Date", "Customer", "GSTIN", "Taxable", "CGST", "SGST",
                "IGST", "Total", "Paid", "Balance", "Status"])
    for i in qs:
        w.writerow([i.number, i.issue_date, i.due_date, i.customer.display_name, i.customer.gstin,
                    i.taxable_amount, i.cgst, i.sgst, i.igst, i.total, i.amount_paid,
                    i.balance_due, i.payment_status_label])
    return resp


def _customer_states():
    return json.dumps({str(c.pk): c.state_code for c in Customer.objects.only("state_code")})


def _save_invoice(request, form, formset, invoice=None):
    with transaction.atomic():
        inv = form.save(commit=False)
        if not inv.place_of_supply:
            inv.place_of_supply = inv.customer.state_code
        action = request.POST.get("action", "issue")
        if invoice is None:
            inv.created_by = request.user
            inv.status = Invoice.STATUS_DRAFT if action == "draft" else Invoice.STATUS_ISSUED
        elif action == "issue" and inv.status == Invoice.STATUS_DRAFT:
            inv.status = Invoice.STATUS_ISSUED
        inv.save()
        formset.instance = inv
        items = formset.save(commit=False)
        for obj in formset.deleted_objects:
            obj.delete()
        for pos, item in enumerate(items):
            item.position = pos
            item.save()
        inv.recalculate()
    return inv


@login_required
def invoice_create(request):
    company = CompanyProfile.get()
    if request.method == "POST":
        form = InvoiceForm(request.POST)
        formset = ItemFormSet(request.POST, prefix="items")
        if form.is_valid() and formset.is_valid():
            inv = _save_invoice(request, form, formset)
            messages.success(request, f"Invoice {inv.number} {'saved as draft' if inv.status == 'draft' else 'created'}.")
            return redirect(inv)
        messages.error(request, "Please fix the highlighted errors.")
    else:
        initial = {"issue_date": timezone.localdate(), "due_date": default_due_date(),
                   "terms": company.default_terms, "notes": company.default_notes}
        if request.GET.get("customer"):
            initial["customer"] = request.GET["customer"]
        form = InvoiceForm(initial=initial)
        formset = ItemFormSet(prefix="items")
    return render(request, "invoices/invoice_form.html", {
        "form": form, "formset": formset, "company": company,
        "next_number": Invoice.next_number(), "customer_states": _customer_states(),
    })


@login_required
def invoice_edit(request, pk):
    inv = get_object_or_404(Invoice, pk=pk)
    if inv.status == Invoice.STATUS_CANCELLED:
        messages.error(request, "Cancelled invoices cannot be edited.")
        return redirect(inv)
    company = CompanyProfile.get()
    if request.method == "POST":
        form = InvoiceForm(request.POST, instance=inv)
        formset = ItemFormSet(request.POST, instance=inv, prefix="items")
        if form.is_valid() and formset.is_valid():
            inv = _save_invoice(request, form, formset, invoice=inv)
            if inv.amount_paid > inv.total:
                messages.warning(request, "Payments received now exceed the invoice total.")
            messages.success(request, f"Invoice {inv.number} updated.")
            return redirect(inv)
        messages.error(request, "Please fix the highlighted errors.")
    else:
        form = InvoiceForm(instance=inv)
        formset = ItemFormSet(instance=inv, prefix="items")
    return render(request, "invoices/invoice_form.html", {
        "form": form, "formset": formset, "company": company, "invoice": inv,
        "next_number": inv.number, "customer_states": _customer_states(),
    })


@login_required
def invoice_detail(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("customer"), pk=pk)
    return render(request, "invoices/invoice_detail.html", {
        "invoice": inv, "company": CompanyProfile.get(),
        "payments": inv.payments.all(), "items": inv.items.all(),
        "payment_form": PaymentForm(invoice=inv) if inv.balance_due > 0 and inv.status == "issued" else None,
    })


@login_required
def invoice_print(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("customer"), pk=pk)
    return render(request, "invoices/invoice_print.html", {
        "invoice": inv, "company": CompanyProfile.get(), "items": inv.items.all(),
        "autoprint": request.GET.get("print") == "1",
    })


@login_required
@require_POST
def invoice_action(request, pk, action):
    inv = get_object_or_404(Invoice, pk=pk)
    if action == "issue" and inv.status == Invoice.STATUS_DRAFT:
        inv.status = Invoice.STATUS_ISSUED
        inv.recalculate()
        messages.success(request, f"Invoice {inv.number} issued.")
    elif action == "cancel" and inv.status != Invoice.STATUS_CANCELLED:
        if inv.payments.exists():
            messages.error(request, "Delete the recorded payments before cancelling this invoice.")
        else:
            inv.status = Invoice.STATUS_CANCELLED
            inv.recalculate()
            messages.success(request, f"Invoice {inv.number} cancelled.")
    elif action == "duplicate":
        with transaction.atomic():
            items = list(inv.items.all())
            inv.pk, inv.number = None, ""
            inv._state.adding = True
            inv.status = Invoice.STATUS_DRAFT
            inv.issue_date = timezone.localdate()
            inv.due_date = default_due_date()
            inv.created_by = request.user
            inv.save()
            for it in items:
                it.pk, it.invoice = None, inv
                it.save()
            inv.recalculate()
        messages.success(request, f"Duplicated as draft {inv.number}.")
    elif action == "delete":
        if inv.payments.exists():
            messages.error(request, "This invoice has payments recorded and cannot be deleted. Cancel it instead.")
        else:
            number = inv.number
            inv.delete()
            messages.success(request, f"Invoice {number} deleted.")
            return redirect("invoices:invoice_list")
    return redirect(inv)


# ------------------------------------------------------------------ payments / receipts
@login_required
def payment_create(request):
    invoice = None
    inv_id = request.GET.get("invoice") or request.POST.get("invoice")
    if inv_id and request.GET.get("invoice"):
        invoice = get_object_or_404(Invoice, pk=inv_id)
    if request.method == "POST":
        form = PaymentForm(request.POST)
        if form.is_valid():
            pay = form.save(commit=False)
            pay.created_by = request.user
            pay.save()
            messages.success(request, f"Payment of ₹{pay.amount} recorded. Receipt {pay.receipt_number} generated.")
            if request.POST.get("next") == "invoice":
                return redirect(pay.invoice)
            return redirect(pay)
        if request.POST.get("next") == "invoice" and inv_id:
            for err in form.errors.values():
                messages.error(request, err[0])
            return redirect("invoices:invoice_detail", pk=inv_id)
    else:
        form = PaymentForm(invoice=invoice)
    return render(request, "invoices/payment_form.html", {"form": form, "invoice": invoice})


@login_required
def receipt_list(request):
    qs = Payment.objects.select_related("invoice", "invoice__customer")
    q = request.GET.get("q", "").strip()
    mode = request.GET.get("mode", "")
    if q:
        qs = qs.filter(Q(receipt_number__icontains=q) | Q(invoice__number__icontains=q) |
                       Q(reference__icontains=q) | Q(invoice__customer__name__icontains=q) |
                       Q(invoice__customer__company_name__icontains=q))
    if mode:
        qs = qs.filter(mode=mode)
    if request.GET.get("from"):
        qs = qs.filter(date__gte=request.GET["from"])
    if request.GET.get("to"):
        qs = qs.filter(date__lte=request.GET["to"])

    if request.GET.get("export") == "csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="swipedeals-receipts-{timezone.localdate()}.csv"'
        w = csv.writer(resp)
        w.writerow(["Receipt No", "Date", "Invoice No", "Customer", "Mode", "Reference", "Amount"])
        for p in qs:
            w.writerow([p.receipt_number, p.date, p.invoice.number, p.invoice.customer.display_name,
                        p.get_mode_display(), p.reference, p.amount])
        return resp

    by_mode = qs.values("mode").annotate(total=Sum("amount"), n=Count("id")).order_by("-total")
    mode_names = dict(Payment.MODE_CHOICES)
    return render(request, "invoices/receipt_list.html", {
        "page": Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page")),
        "total": _sum(qs, "amount"), "count": qs.count(),
        "by_mode": [{"mode": mode_names.get(r["mode"], r["mode"]), **r} for r in by_mode],
        "modes": Payment.MODE_CHOICES, "q": q, "mode": mode,
    })


@login_required
def receipt_detail(request, pk):
    pay = get_object_or_404(Payment.objects.select_related("invoice", "invoice__customer"), pk=pk)
    return render(request, "invoices/receipt_detail.html", {
        "payment": pay, "invoice": pay.invoice, "company": CompanyProfile.get(),
        "autoprint": request.GET.get("print") == "1",
    })


@login_required
@require_POST
def receipt_delete(request, pk):
    pay = get_object_or_404(Payment, pk=pk)
    inv = pay.invoice
    number = pay.receipt_number
    pay.delete()
    messages.success(request, f"Receipt {number} deleted and invoice balance updated.")
    return redirect(inv)


# ------------------------------------------------------------------ customers
@login_required
def customer_list(request):
    qs = Customer.objects.annotate(
        n_invoices=Count("invoices", filter=Q(invoices__status=Invoice.STATUS_ISSUED)),
        billed=Sum("invoices__total", filter=Q(invoices__status=Invoice.STATUS_ISSUED)),
        paid=Sum("invoices__amount_paid", filter=Q(invoices__status=Invoice.STATUS_ISSUED)),
        due=Sum("invoices__balance_due", filter=Q(invoices__status=Invoice.STATUS_ISSUED)),
    )
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(company_name__icontains=q) | Q(email__icontains=q) |
                       Q(phone__icontains=q) | Q(gstin__icontains=q) | Q(city__icontains=q))
    if request.GET.get("filter") == "due":
        qs = qs.filter(due__gt=0)
    return render(request, "invoices/customer_list.html", {
        "page": Paginator(qs.order_by("company_name", "name"), PAGE_SIZE).get_page(request.GET.get("page")),
        "q": q, "count": Customer.objects.count(),
    })


@login_required
def customer_form(request, pk=None):
    customer = get_object_or_404(Customer, pk=pk) if pk else None
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        c = form.save()
        messages.success(request, f"Customer {c.display_name} saved.")
        nxt = request.GET.get("next")
        if nxt == "invoice":
            return redirect(f"{reverse('invoices:invoice_create')}?customer={c.pk}")
        return redirect(c)
    return render(request, "invoices/customer_form.html", {"form": form, "customer": customer})


@login_required
def customer_detail(request, pk):
    c = get_object_or_404(Customer, pk=pk)
    invoices = c.invoices.all()
    payments = Payment.objects.filter(invoice__customer=c).select_related("invoice")
    return render(request, "invoices/customer_detail.html", {
        "customer": c, "invoices": invoices, "payments": payments[:10],
        "billed": c.total_billed, "paid": c.total_paid, "due": c.balance,
        "overdue": _sum(_billable().filter(customer=c, balance_due__gt=0,
                                           due_date__lt=timezone.localdate()), "balance_due"),
    })


@login_required
@require_POST
def customer_delete(request, pk):
    c = get_object_or_404(Customer, pk=pk)
    try:
        c.delete()
        messages.success(request, f"Customer {c.display_name} deleted.")
        return redirect("invoices:customer_list")
    except ProtectedError:
        messages.error(request, "This customer has invoices and cannot be deleted.")
        return redirect(c)


# ------------------------------------------------------------------ reports
@login_required
def reports(request):
    today = timezone.localdate()
    pending = _billable().filter(balance_due__gt=0).select_related("customer").order_by("due_date")
    buckets = [
        {"key": "current", "label": "Not yet due", "amount": ZERO, "count": 0},
        {"key": "1_30", "label": "1–30 days", "amount": ZERO, "count": 0},
        {"key": "31_60", "label": "31–60 days", "amount": ZERO, "count": 0},
        {"key": "61_90", "label": "61–90 days", "amount": ZERO, "count": 0},
        {"key": "90p", "label": "90+ days", "amount": ZERO, "count": 0},
    ]
    rows = []
    for inv in pending:
        days = (today - inv.due_date).days
        idx = 0 if days <= 0 else 1 if days <= 30 else 2 if days <= 60 else 3 if days <= 90 else 4
        buckets[idx]["amount"] += inv.balance_due
        buckets[idx]["count"] += 1
        rows.append({"inv": inv, "days": max(days, 0), "bucket": buckets[idx]["label"]})
    total_pending = sum((b["amount"] for b in buckets), ZERO)
    for b in buckets:
        b["pct"] = round(float(b["amount"] / total_pending * 100), 1) if total_pending else 0

    fy_start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    fy_qs = _billable().filter(issue_date__gte=fy_start)
    tax = fy_qs.aggregate(taxable=Sum("taxable_amount"), cgst=Sum("cgst"), sgst=Sum("sgst"),
                          igst=Sum("igst"), total=Sum("total"))
    tax["gst"] = (tax["cgst"] or ZERO) + (tax["sgst"] or ZERO) + (tax["igst"] or ZERO)

    return render(request, "invoices/reports.html", {
        "rows": rows, "buckets": buckets, "total_pending": total_pending,
        "tax": tax, "fy": financial_year(today),
        "fy_collected": _sum(Payment.objects.filter(date__gte=fy_start), "amount"),
    })


# ------------------------------------------------------------------ settings
@login_required
def company_settings(request):
    company = CompanyProfile.get()
    form = CompanyProfileForm(request.POST or None, instance=company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Company details updated. They will appear on all invoices.")
        return redirect("invoices:settings")
    return render(request, "invoices/settings.html", {"form": form, "company": company})
