from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from funding.models import Account, Contract

CONTRACTS = [
    ("1", "12000.25", "126722.64"),
    ("2", "6000.00", "21120.00"),
    ("3", "6000.00", "63360.00"),
    ("4", "6000.00", "63360.00"),
    ("5", "6000.00", "63360.00"),
    ("6", "6000.00", "63360.00"),
]


class Command(BaseCommand):
    help = "Create local demo data and show the usernames for the two demo roles."

    @transaction.atomic
    def handle(self, *args, **options):
        users = get_user_model().objects
        customer, _ = users.get_or_create(username="seeder-demo")
        reviewer, _ = users.get_or_create(username="seeder-reviewer", defaults={"is_staff": True})
        account, _ = Account.objects.get_or_create(
            user=customer, defaults={"credit_limit": Decimal("880000.00")}
        )
        for reference, per_payment, financeable in CONTRACTS:
            Contract.objects.get_or_create(
                account=account, reference=reference,
                defaults={
                    "name": f"Contract {reference}",
                    "payment_amount": Decimal(per_payment),
                    "financeable_amount": Decimal(financeable),
                },
            )
        self.stdout.write(f"Customer username: {customer.username}")
        self.stdout.write(f"Reviewer username: {reviewer.username}")
        self.stdout.write("Set a password for each user with manage.py changepassword.")
