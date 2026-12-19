from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.forms import inlineformset_factory

from .models import CompanyProfile, Customer, Invoice, InvoiceItem, Payment


class StyledMixin:
    """Adds the SwipeDeals input classes to every widget."""

    def _style(self):
        for name, field in self.fields.items():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "sd-check")
            elif isinstance(w, (forms.Select,)):
                w.attrs.setdefault("class", "sd-input sd-select")
            elif isinstance(w, forms.Textarea):
                w.attrs.setdefault("class", "sd-input sd-textarea")
                w.attrs.setdefault("rows", 3)
            else:
                w.attrs.setdefault("class", "sd-input")
            if field.required and not isinstance(w, forms.CheckboxInput):
                field.label_suffix = ""


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": "sd-input sd-input-lg", "placeholder": "Enter your username", "autofocus": True})
        self.fields["password"].widget.attrs.update(
            {"class": "sd-input sd-input-lg", "placeholder": "Enter your password"})


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class CustomerForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["company_name", "name", "email", "phone", "gstin", "billing_address",
                  "city", "state_code", "pincode", "notes"]
        widgets = {"billing_address": forms.Textarea(attrs={"rows": 3}),
                   "notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["gstin"].widget.attrs["placeholder"] = "e.g. 36ABCDE1234F1Z5"
        self.fields["company_name"].widget.attrs["placeholder"] = "Business / dealership name"

    def clean_gstin(self):
        g = (self.cleaned_data.get("gstin") or "").strip().upper()
        if g and len(g) != 15:
            raise forms.ValidationError("GSTIN must be 15 characters.")
        return g


class InvoiceForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["customer", "issue_date", "due_date", "reference", "place_of_supply", "supply_type",
                  "discount_amount", "shipping_charges", "round_off_total", "notes", "terms"]
        widgets = {
            "issue_date": DateInput(),
            "due_date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 2}),
            "terms": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["customer"].queryset = Customer.objects.order_by("company_name", "name")
        self.fields["customer"].empty_label = "Select a customer…"
        self.fields["place_of_supply"].required = False
        for f in ("discount_amount", "shipping_charges"):
            self.fields[f].widget.attrs.update({"step": "0.01", "min": "0", "data-calc": "1"})

    def clean(self):
        data = super().clean()
        issue, due = data.get("issue_date"), data.get("due_date")
        if issue and due and due < issue:
            self.add_error("due_date", "Due date cannot be before the invoice date.")
        return data


class GstRateField(forms.TypedChoiceField):
    """GST % select that accepts 18, 18.0 or 18.00 and always pre-selects the saved rate."""

    def to_python(self, value):
        try:
            return f"{Decimal(str(value)):.2f}"
        except Exception:
            return super().to_python(value)


class InvoiceItemForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = InvoiceItem
        fields = ["description", "details", "hsn_sac", "quantity", "unit", "rate",
                  "discount_percent", "tax_rate"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tax_rate"] = GstRateField(
            label="GST %", coerce=Decimal, initial="18.00",
            choices=[(f"{v:.2f}", label) for v, label in InvoiceItem.GST_RATES])
        if self.instance.pk:
            self.initial["tax_rate"] = f"{self.instance.tax_rate:.2f}"
        self._style()
        self.fields["description"].widget.attrs["placeholder"] = "Item or service name"
        self.fields["details"].widget.attrs.update(
            {"placeholder": "Short description (optional)", "class": "sd-input details"})
        self.fields["hsn_sac"].widget.attrs["placeholder"] = "998365"
        for f in ("quantity", "rate", "discount_percent"):
            self.fields[f].widget.attrs.update({"step": "0.01", "min": "0", "data-calc": "1"})
        self.fields["tax_rate"].widget.attrs["data-calc"] = "1"
        self.fields["rate"].widget.attrs["placeholder"] = "0.00"


class BaseItemFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if not rows:
            raise forms.ValidationError("Add at least one line item to the invoice.")


ItemFormSet = inlineformset_factory(
    Invoice, InvoiceItem, form=InvoiceItemForm, formset=BaseItemFormSet,
    extra=0, can_delete=True, min_num=1, validate_min=False,
)


class PaymentForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["invoice", "date", "amount", "mode", "reference", "notes"]
        widgets = {"date": DateInput()}

    def __init__(self, *args, invoice=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        qs = Invoice.objects.filter(status=Invoice.STATUS_ISSUED, balance_due__gt=0).select_related("customer")
        if invoice is not None:
            qs = Invoice.objects.filter(pk=invoice.pk)
            self.fields["invoice"].initial = invoice.pk
            self.fields["amount"].initial = invoice.balance_due
        self.fields["invoice"].queryset = qs
        self.fields["invoice"].label_from_instance = (
            lambda i: f"{i.number} — {i.customer.display_name} (due ₹{i.balance_due})")
        self.fields["amount"].widget.attrs.update({"step": "0.01", "min": "0.01"})
        self.fields["reference"].widget.attrs["placeholder"] = "UTR / UPI ref / cheque no."

    def clean(self):
        data = super().clean()
        inv, amount = data.get("invoice"), data.get("amount")
        if inv and amount is not None:
            if inv.status != Invoice.STATUS_ISSUED:
                raise forms.ValidationError("Payments can only be recorded against issued invoices.")
            if amount > inv.balance_due + Decimal("0.00"):
                self.add_error("amount", f"Amount exceeds the balance due (₹{inv.balance_due}).")
        return data


class CompanyProfileForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = CompanyProfile
        exclude = ["updated_at"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3}),
                   "default_terms": forms.Textarea(attrs={"rows": 5}),
                   "default_notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
