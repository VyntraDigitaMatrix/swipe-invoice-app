from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

TWO = Decimal("0.01")
ZERO = Decimal("0.00")


def q2(value):
    return Decimal(value or 0).quantize(TWO, rounding=ROUND_HALF_UP)


def financial_year(d=None):
    """Indian financial year label, e.g. 2026-27 (April to March)."""
    d = d or timezone.localdate()
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


INDIAN_STATES = [
    ("01", "Jammu & Kashmir"), ("02", "Himachal Pradesh"), ("03", "Punjab"),
    ("04", "Chandigarh"), ("05", "Uttarakhand"), ("06", "Haryana"), ("07", "Delhi"),
    ("08", "Rajasthan"), ("09", "Uttar Pradesh"), ("10", "Bihar"), ("11", "Sikkim"),
    ("12", "Arunachal Pradesh"), ("13", "Nagaland"), ("14", "Manipur"), ("15", "Mizoram"),
    ("16", "Tripura"), ("17", "Meghalaya"), ("18", "Assam"), ("19", "West Bengal"),
    ("20", "Jharkhand"), ("21", "Odisha"), ("22", "Chhattisgarh"), ("23", "Madhya Pradesh"),
    ("24", "Gujarat"), ("26", "Dadra & Nagar Haveli and Daman & Diu"), ("27", "Maharashtra"),
    ("29", "Karnataka"), ("30", "Goa"), ("31", "Lakshadweep"), ("32", "Kerala"),
    ("33", "Tamil Nadu"), ("34", "Puducherry"), ("35", "Andaman & Nicobar Islands"),
    ("36", "Telangana"), ("37", "Andhra Pradesh"), ("38", "Ladakh"), ("97", "Other Territory"),
]
STATE_NAMES = dict(INDIAN_STATES)


class CompanyProfile(models.Model):
    """Single row holding SwipeDeals' billing identity, printed on every invoice."""

    name = models.CharField(max_length=150, default="SwipeDeals")
    legal_name = models.CharField(max_length=200, blank=True, default="SwipeDeals")
    tagline = models.CharField(max_length=150, blank=True, default="Buy. Sell. Compare. Discover.")
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_code = models.CharField(max_length=2, choices=INDIAN_STATES, default="36")
    pincode = models.CharField(max_length=10, blank=True)
    country = models.CharField(max_length=60, default="India")
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    pan = models.CharField("PAN", max_length=10, blank=True)
    cin = models.CharField("CIN", max_length=21, blank=True)
    email = models.EmailField(blank=True, default="support@swipedeals.in")
    phone = models.CharField(max_length=30, blank=True)
    website = models.CharField(max_length=100, blank=True, default="www.swipedeals.in")

    bank_name = models.CharField(max_length=100, blank=True)
    account_name = models.CharField(max_length=150, blank=True)
    account_number = models.CharField(max_length=30, blank=True)
    ifsc = models.CharField("IFSC", max_length=11, blank=True)
    branch = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField("UPI ID", max_length=60, blank=True)

    invoice_prefix = models.CharField(max_length=12, default="SD-INV")
    receipt_prefix = models.CharField(max_length=12, default="SD-RCT")
    default_due_days = models.PositiveIntegerField(default=15)
    default_terms = models.TextField(
        blank=True,
        default=(
            "1. Payment is due within the period mentioned on this invoice.\n"
            "2. Please quote the invoice number when making the payment.\n"
            "3. Interest @18% p.a. may be charged on payments received after the due date.\n"
            "4. Subject to local jurisdiction."
        ),
    )
    default_notes = models.TextField(blank=True, default="Thank you for doing business with SwipeDeals!")
    signatory_name = models.CharField(max_length=100, blank=True, default="Authorised Signatory")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Company profile"

    def __str__(self):
        return self.name

    @property
    def state(self):
        return STATE_NAMES.get(self.state_code, "")

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Customer(models.Model):
    name = models.CharField("Contact name", max_length=150)
    company_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    billing_address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_code = models.CharField("State", max_length=2, choices=INDIAN_STATES, default="36")
    pincode = models.CharField(max_length=10, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["company_name", "name"]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.company_name or self.name

    @property
    def state(self):
        return STATE_NAMES.get(self.state_code, "")

    def get_absolute_url(self):
        return reverse("invoices:customer_detail", args=[self.pk])

    def _billable(self):
        return self.invoices.exclude(status__in=[Invoice.STATUS_DRAFT, Invoice.STATUS_CANCELLED])

    @property
    def total_billed(self):
        return self._billable().aggregate(s=Sum("total"))["s"] or ZERO

    @property
    def total_paid(self):
        return self._billable().aggregate(s=Sum("amount_paid"))["s"] or ZERO

    @property
    def balance(self):
        return self._billable().aggregate(s=Sum("balance_due"))["s"] or ZERO


class Invoice(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_ISSUED = "issued"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_ISSUED, "Issued"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    SUPPLY_INTRA = "intra"
    SUPPLY_INTER = "inter"
    SUPPLY_CHOICES = [
        (SUPPLY_INTRA, "Intra-state (CGST + SGST)"),
        (SUPPLY_INTER, "Inter-state (IGST)"),
    ]

    number = models.CharField(max_length=40, unique=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="invoices")
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    reference = models.CharField("PO / Reference no.", max_length=60, blank=True)
    place_of_supply = models.CharField(max_length=2, choices=INDIAN_STATES, blank=True)
    supply_type = models.CharField(max_length=5, choices=SUPPLY_CHOICES, default=SUPPLY_INTRA)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ISSUED)

    discount_amount = models.DecimalField("Extra discount (₹)", max_digits=12, decimal_places=2, default=ZERO,
                                          validators=[MinValueValidator(0)])
    shipping_charges = models.DecimalField("Shipping / other charges (₹)", max_digits=12, decimal_places=2,
                                           default=ZERO, validators=[MinValueValidator(0)])
    round_off_total = models.BooleanField("Round off total", default=True)

    notes = models.TextField(blank=True)
    terms = models.TextField("Terms & conditions", blank=True)

    # Stored totals (recalculated on every save of items / payments)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    item_discount_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    cgst = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    sgst = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    igst = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    round_off = models.DecimalField(max_digits=6, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    balance_due = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-id"]

    def __str__(self):
        return self.number

    def get_absolute_url(self):
        return reverse("invoices:invoice_detail", args=[self.pk])

    # ---------- numbering ----------
    @staticmethod
    def next_number(issue_date=None):
        company = CompanyProfile.get()
        fy = financial_year(issue_date)
        prefix = f"{company.invoice_prefix}/{fy}/"
        last = (Invoice.objects.filter(number__startswith=prefix)
                .order_by("-number").values_list("number", flat=True).first())
        seq = int(last.rsplit("/", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        if not self.number:
            with transaction.atomic():
                self.number = Invoice.next_number(self.issue_date)
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    # ---------- totals ----------
    def recalculate(self, save=True):
        items = list(self.items.all())
        subtotal = sum((i.gross_amount for i in items), ZERO)
        item_disc = sum((i.discount_value for i in items), ZERO)
        taxable_items = sum((i.taxable_value for i in items), ZERO)

        extra = min(q2(self.discount_amount), taxable_items) if taxable_items else ZERO
        ratio = (taxable_items - extra) / taxable_items if taxable_items else Decimal(1)

        tax = q2(sum((i.taxable_value * ratio * i.tax_rate / 100 for i in items), ZERO))
        taxable = q2(taxable_items - extra)

        if self.supply_type == self.SUPPLY_INTER:
            self.igst, self.cgst, self.sgst = tax, ZERO, ZERO
        else:
            half = q2(tax / 2)
            self.cgst, self.sgst, self.igst = half, tax - half, ZERO
            tax = self.cgst + self.sgst

        raw_total = taxable + tax + q2(self.shipping_charges)
        if self.round_off_total:
            rounded = raw_total.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            self.round_off = q2(rounded - raw_total)
            total = q2(rounded)
        else:
            self.round_off = ZERO
            total = q2(raw_total)

        self.subtotal = q2(subtotal)
        self.item_discount_total = q2(item_disc)
        self.taxable_amount = taxable
        self.tax_total = q2(tax)
        self.total = total
        self._apply_payments()
        if save:
            super().save()

    def _apply_payments(self):
        paid = self.payments.aggregate(s=Sum("amount"))["s"] if self.pk else None
        self.amount_paid = q2(paid or 0)
        self.balance_due = q2(max(self.total - self.amount_paid, ZERO)) \
            if self.status != self.STATUS_CANCELLED else ZERO

    def refresh_payments(self):
        self._apply_payments()
        super().save(update_fields=["amount_paid", "balance_due", "updated_at"])

    # ---------- status ----------
    @property
    def payment_status(self):
        if self.status == self.STATUS_CANCELLED:
            return "cancelled"
        if self.status == self.STATUS_DRAFT:
            return "draft"
        if self.total > 0 and self.balance_due <= 0:
            return "paid"
        if self.due_date and self.due_date < timezone.localdate():
            return "overdue"
        if self.amount_paid > 0:
            return "partial"
        return "unpaid"

    @property
    def payment_status_label(self):
        return {
            "paid": "Paid", "partial": "Partially paid", "unpaid": "Unpaid",
            "overdue": "Overdue", "draft": "Draft", "cancelled": "Cancelled",
        }[self.payment_status]

    @property
    def days_overdue(self):
        if self.payment_status != "overdue":
            return 0
        return (timezone.localdate() - self.due_date).days

    @property
    def paid_percent(self):
        if not self.total:
            return 0
        return min(100, int(self.amount_paid * 100 / self.total))

    @property
    def place_of_supply_name(self):
        return STATE_NAMES.get(self.place_of_supply, "")

    def tax_breakup(self):
        """Group taxable value and tax by GST rate (for the HSN/GST summary)."""
        taxable_items = sum((i.taxable_value for i in self.items.all()), ZERO)
        extra = min(q2(self.discount_amount), taxable_items) if taxable_items else ZERO
        ratio = (taxable_items - extra) / taxable_items if taxable_items else Decimal(1)
        groups = {}
        for i in self.items.all():
            g = groups.setdefault(i.tax_rate, {"rate": i.tax_rate, "taxable": ZERO, "tax": ZERO})
            g["taxable"] += i.taxable_value * ratio
            g["tax"] += i.taxable_value * ratio * i.tax_rate / 100
        rows = []
        for rate in sorted(groups):
            g = groups[rate]
            tax = q2(g["tax"])
            rows.append({
                "rate": rate, "taxable": q2(g["taxable"]), "tax": tax,
                "half_rate": rate / 2, "half_tax": q2(tax / 2),
            })
        return rows


class InvoiceItem(models.Model):
    # Values carry two decimals so they match what the DB returns (e.g. 18.00)
    # and the saved rate is pre-selected when an invoice is edited.
    GST_RATES = [(Decimal("0.00"), "0%"), (Decimal("5.00"), "5%"), (Decimal("12.00"), "12%"),
                 (Decimal("18.00"), "18%"), (Decimal("28.00"), "28%")]
    UNIT_CHOICES = [("nos", "Nos"), ("pcs", "Pcs"), ("hrs", "Hours"), ("days", "Days"),
                    ("month", "Month"), ("year", "Year"), ("listing", "Listing"),
                    ("plan", "Plan"), ("kg", "Kg"), ("set", "Set")]

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    description = models.CharField("Item / service", max_length=255)
    details = models.CharField(max_length=255, blank=True)
    hsn_sac = models.CharField("HSN/SAC", max_length=10, blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1"),
                                   validators=[MinValueValidator(Decimal("0.01"))])
    unit = models.CharField(max_length=10, choices=UNIT_CHOICES, default="nos")
    rate = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    discount_percent = models.DecimalField("Disc %", max_digits=5, decimal_places=2, default=ZERO,
                                           validators=[MinValueValidator(0)])
    tax_rate = models.DecimalField("GST %", max_digits=5, decimal_places=2, choices=GST_RATES,
                                   default=Decimal("18.00"))
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.description

    @property
    def gross_amount(self):
        return q2((self.quantity or 0) * (self.rate or 0))

    @property
    def discount_value(self):
        return q2(self.gross_amount * (self.discount_percent or 0) / 100)

    @property
    def taxable_value(self):
        return self.gross_amount - self.discount_value

    @property
    def tax_value(self):
        return q2(self.taxable_value * (self.tax_rate or 0) / 100)

    @property
    def line_total(self):
        return self.taxable_value + self.tax_value


class Payment(models.Model):
    MODE_CHOICES = [
        ("upi", "UPI"), ("bank", "Bank transfer (NEFT/RTGS/IMPS)"), ("cash", "Cash"),
        ("card", "Card"), ("cheque", "Cheque"), ("gateway", "Payment gateway"), ("other", "Other"),
    ]

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    receipt_number = models.CharField(max_length=40, unique=True, editable=False)
    date = models.DateField(default=timezone.localdate)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default="upi")
    reference = models.CharField("Transaction / cheque ref.", max_length=100, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.receipt_number

    def get_absolute_url(self):
        return reverse("invoices:receipt_detail", args=[self.pk])

    @staticmethod
    def next_number(d=None):
        company = CompanyProfile.get()
        prefix = f"{company.receipt_prefix}/{financial_year(d)}/"
        last = (Payment.objects.filter(receipt_number__startswith=prefix)
                .order_by("-receipt_number").values_list("receipt_number", flat=True).first())
        seq = int(last.rsplit("/", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = Payment.next_number(self.date)
        super().save(*args, **kwargs)
        self.invoice.refresh_payments()

    def delete(self, *args, **kwargs):
        invoice = self.invoice
        result = super().delete(*args, **kwargs)
        invoice.refresh_payments()
        return result


def default_due_date(issue=None):
    issue = issue or timezone.localdate()
    return issue + timedelta(days=CompanyProfile.get().default_due_days)
