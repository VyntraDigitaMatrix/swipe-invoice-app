"""Load realistic demo data: python manage.py seed_demo  (use --reset to wipe invoices first)."""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from invoices.models import CompanyProfile, Customer, Invoice, InvoiceItem, Payment

CUSTOMERS = [
    ("Ravi Kumar", "Sri Sai Motors", "36", "Hyderabad", "36AAKFS1234M1Z2", "9848012345"),
    ("Anjali Reddy", "Reddy Auto Hub", "36", "Warangal", "36BBNPR5566K1Z9", "9000112233"),
    ("Mohammed Irfan", "Deccan Cars Pvt Ltd", "36", "Hyderabad", "36AAECD7788Q1ZP", "9703344556"),
    ("Suresh Babu", "Vijaya Electronics", "37", "Vijayawada", "37AAJFV2211L1ZQ", "9866554433"),
    ("Priya Nair", "Kochi Realty Group", "32", "Kochi", "32AAGCK9087H1Z4", "9447001122"),
    ("Arjun Mehta", "Mehta Spare Parts", "27", "Pune", "", "9822098220"),
    ("Kavya Rao", "Bengaluru Wheels", "29", "Bengaluru", "29AAHFB4455J1ZB", "9886012345"),
]
ITEMS = [
    ("Dealer Premium Plan — Annual", "Unlimited listings, featured badge, priority support", "998365", "plan", Decimal("24999")),
    ("Featured listing boost", "7-day homepage spotlight", "998365", "listing", Decimal("1499")),
    ("Dealer Standard Plan — Quarterly", "Up to 50 active listings", "998365", "plan", Decimal("7499")),
    ("Vehicle inspection service", "200-point certified inspection", "998714", "nos", Decimal("1999")),
    ("Photography & listing setup", "Professional photos for 10 vehicles", "998385", "set", Decimal("4500")),
    ("RC transfer assistance", "Documentation and RTO coordination", "998399", "nos", Decimal("2500")),
    ("Lead pack — 100 verified buyer leads", "Valid for 60 days", "998365", "nos", Decimal("8999")),
]


class Command(BaseCommand):
    help = "Create demo customers, invoices and payments for SwipeDeals"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing invoices/payments/customers first")

    @transaction.atomic
    def handle(self, *args, **opts):
        random.seed(7)
        if opts["reset"]:
            Payment.objects.all().delete()
            Invoice.objects.all().delete()
            Customer.objects.all().delete()

        company = CompanyProfile.get()
        if not company.address:
            company.address = "Plot No. 12, Hitech City Main Road, Madhapur"
            company.city, company.pincode, company.state_code = "Hyderabad", "500081", "36"
            company.bank_name, company.account_name = "HDFC Bank", "SwipeDeals"
            company.account_number, company.ifsc, company.branch = "50200012345678", "HDFC0001234", "Madhapur"
            company.upi_id = "swipedeals@hdfcbank"
            company.save()

        customers = []
        for name, comp, st, city, gst, phone in CUSTOMERS:
            c, _ = Customer.objects.get_or_create(
                company_name=comp,
                defaults=dict(name=name, state_code=st, city=city, gstin=gst, phone=phone,
                              email=f"accounts@{comp.split()[0].lower()}.in",
                              billing_address=f"{random.randint(1, 99)}-{random.randint(1, 400)}, Main Road"))
            customers.append(c)

        today = timezone.localdate()
        for n in range(18):
            c = random.choice(customers)
            issue = today - timedelta(days=random.randint(0, 170))
            inv = Invoice.objects.create(
                customer=c, issue_date=issue, due_date=issue + timedelta(days=random.choice([7, 15, 30])),
                place_of_supply=c.state_code,
                supply_type=Invoice.SUPPLY_INTRA if c.state_code == company.state_code else Invoice.SUPPLY_INTER,
                notes=company.default_notes, terms=company.default_terms,
                reference=f"PO-{random.randint(1000, 9999)}" if random.random() < .4 else "",
            )
            for pos, (desc, det, hsn, unit, rate) in enumerate(random.sample(ITEMS, random.randint(1, 3))):
                InvoiceItem.objects.create(invoice=inv, description=desc, details=det, hsn_sac=hsn, unit=unit,
                                           quantity=Decimal(random.choice([1, 1, 2, 3])), rate=rate,
                                           discount_percent=Decimal(random.choice([0, 0, 5, 10])),
                                           tax_rate=Decimal("18"), position=pos)
            inv.recalculate()
            roll = random.random()
            if roll < .45:
                Payment.objects.create(invoice=inv, amount=inv.balance_due, mode=random.choice(["upi", "bank", "card"]),
                                       date=min(today, issue + timedelta(days=random.randint(1, 20))),
                                       reference=f"UTR{random.randint(10**9, 10**10)}")
            elif roll < .7:
                Payment.objects.create(invoice=inv, amount=(inv.total * Decimal("0.4")).quantize(Decimal("1")),
                                       mode="upi", date=min(today, issue + timedelta(days=3)),
                                       reference=f"UPI{random.randint(10**8, 10**9)}")
        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {Customer.objects.count()} customers, {Invoice.objects.count()} invoices, "
            f"{Payment.objects.count()} receipts."))
