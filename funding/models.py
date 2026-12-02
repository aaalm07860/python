from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class Account(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2)
    term_months = models.PositiveSmallIntegerField(default=12)
    fee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("12.00"))

    class Meta:
        db_table = "accounts"
        constraints = [
            models.CheckConstraint(condition=Q(term_months__gte=1), name="account_positive_term"),
            models.CheckConstraint(condition=Q(credit_limit__gte=0), name="account_nonnegative_credit"),
            models.CheckConstraint(
                condition=Q(fee_rate__gte=0, fee_rate__lte=99), name="account_valid_fee_rate"
            ),
        ]


class Contract(models.Model):
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="contracts")
    reference = models.CharField(max_length=50)
    name = models.CharField(max_length=100)
    payment_frequency = models.CharField(max_length=20, default="monthly")
    payment_amount = models.DecimalField(max_digits=14, decimal_places=2)
    financeable_amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        db_table = "contracts"
        constraints = [
            models.UniqueConstraint(fields=["account", "reference"], name="unique_contract_reference"),
            models.CheckConstraint(
                condition=Q(payment_amount__gt=0, financeable_amount__gt=0),
                name="contract_positive_amounts",
            ),
        ]


class CashKick(models.Model):
    class Status(models.TextChoices):
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="cash_kicks")
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status, default=Status.UNDER_REVIEW)
    term_months = models.PositiveSmallIntegerField()
    fee_rate = models.DecimalField(max_digits=5, decimal_places=2)
    payout_amount = models.DecimalField(max_digits=14, decimal_places=2)
    payback_amount = models.DecimalField(max_digits=14, decimal_places=2)
    fee_amount = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)
    request_key = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)

    class Meta:
        db_table = "cash_kicks"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["account", "request_key"], name="unique_account_request"),
        ]


class CashKickContract(models.Model):
    cash_kick = models.ForeignKey(CashKick, on_delete=models.CASCADE, related_name="allocations")
    contract = models.ForeignKey(Contract, on_delete=models.PROTECT, related_name="allocations")
    payout_amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        db_table = "cash_kick_contracts"
        constraints = [
            models.UniqueConstraint(fields=["cash_kick", "contract"], name="unique_cash_kick_contract"),
            models.CheckConstraint(condition=Q(payout_amount__gt=0), name="allocation_positive_payout"),
        ]


class Payment(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "upcoming", "Upcoming"
        PAID = "paid", "Paid"

    cash_kick = models.ForeignKey(CashKick, on_delete=models.CASCADE, related_name="payments")
    installment_number = models.PositiveSmallIntegerField()
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status, default=Status.UPCOMING)

    class Meta:
        db_table = "payments"
        ordering = ["due_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["cash_kick", "installment_number"], name="unique_cash_kick_installment"
            ),
        ]
