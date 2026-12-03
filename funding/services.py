import calendar
import hashlib
import json
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from .errors import Conflict
from .models import Account, CashKick, CashKickContract, Payment

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MAX_ALLOCATIONS = 100
MAX_AMOUNT = Decimal("999999999999.99")
ACTIVE_STATUSES = [CashKick.Status.UNDER_REVIEW, CashKick.Status.APPROVED]


def account_for(user):
    try:
        return Account.objects.get(user=user)
    except Account.DoesNotExist as error:
        raise NotFound("No funding account is configured.") from error


def available_credit(account):
    reserved = account.cash_kicks.filter(status__in=ACTIVE_STATUSES).aggregate(
        total=Sum("payback_amount", default=ZERO)
    )["total"]
    return max(ZERO, account.credit_limit - reserved)


def contracts_with_balances(account):
    return account.contracts.annotate(
        financed_amount=Sum(
            "allocations__payout_amount",
            filter=Q(allocations__cash_kick__status__in=ACTIVE_STATUSES),
            default=ZERO,
        )
    ).order_by("id")


def quote(account, allocations):
    if not allocations:
        return dict(term_months=account.term_months, fee_rate=ZERO, payout_amount=ZERO,
                    fee_amount=ZERO, payback_amount=ZERO)

    contracts = {
        contract.id: contract
        for contract in contracts_with_balances(account).filter(
            id__in=[allocation["contract_id"] for allocation in allocations]
        )
    }
    payout = ZERO
    for allocation in allocations:
        contract = contracts.get(allocation["contract_id"])
        if contract is None:
            raise ValidationError({"allocations": "A selected contract is unavailable for this account."})
        amount = allocation["payout_amount"]
        if amount > contract.financeable_amount - contract.financed_amount:
            raise Conflict("A selected contract has insufficient available balance.")
        payout += amount
    payback = (payout / (1 - account.fee_rate / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
    if payback < account.term_months * CENT:
        raise ValidationError({"allocations": "Payback must cover at least one cent per installment."})
    if payback > min(MAX_AMOUNT, available_credit(account)):
        raise Conflict("The payback amount exceeds available credit.")
    return {
        "term_months": account.term_months,
        "fee_rate": account.fee_rate,
        "payout_amount": payout,
        "fee_amount": payback - payout,
        "payback_amount": payback,
    }


@transaction.atomic
def create_cash_kick(account, name, allocations, request_key):
    account = Account.objects.select_for_update().get(pk=account.pk)
    canonical = sorted((item["contract_id"], str(item["payout_amount"])) for item in allocations)
    fingerprint = hashlib.sha256(json.dumps([name, canonical]).encode()).hexdigest()
    existing = account.cash_kicks.filter(request_key=request_key).first()
    if existing:
        if existing.request_fingerprint != fingerprint:
            raise Conflict("This request key was previously used with different data.")
        return existing, False
    cash_kick = account.cash_kicks.create(
        name=name, request_key=request_key, request_fingerprint=fingerprint, **quote(account, allocations)
    )
    CashKickContract.objects.bulk_create(
        CashKickContract(cash_kick=cash_kick, **allocation) for allocation in allocations
    )
    return cash_kick, True


def installment_date(start, offset):
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    month += 1
    return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))


@transaction.atomic
def review_cash_kick(pk, status):
    account_id = CashKick.objects.filter(pk=pk).values_list("account_id", flat=True).first()
    if account_id is None:
        raise NotFound("Cash kick not found.")
    Account.objects.select_for_update().get(pk=account_id)
    cash_kick = CashKick.objects.get(pk=pk)
    if cash_kick.status == status:
        return cash_kick
    if cash_kick.status != CashKick.Status.UNDER_REVIEW:
        raise Conflict("This cash kick has already been reviewed.")
    cash_kick.status = status
    cash_kick.reviewed_at = timezone.now()
    cash_kick.save(update_fields=["status", "reviewed_at"])
    if status == CashKick.Status.APPROVED:
        cents, remainder = divmod(int(cash_kick.payback_amount * 100), cash_kick.term_months)
        Payment.objects.bulk_create(
            Payment(
                cash_kick=cash_kick,
                installment_number=number,
                due_date=installment_date(cash_kick.reviewed_at.date(), number),
                amount=Decimal(cents + (number <= remainder)) * CENT,
            )
            for number in range(1, cash_kick.term_months + 1)
        )
    return cash_kick


def selectable_contracts(account):
    return (
        contracts_with_balances(account)
        .annotate(available_amount=F("financeable_amount") - F("financed_amount"))
        .filter(available_amount__gte=CENT / 2)
        .order_by("-available_amount", "id")
    )[:MAX_ALLOCATIONS]


def maximum_payout(account, credit):
    payout_fraction = 1 - account.fee_rate / 100
    # Half-up rounds the upper half-cent boundary to the next cent.
    credit_boundary = (min(credit, MAX_AMOUNT) + CENT / 2) * payout_fraction
    credit_cap = credit_boundary.quantize(CENT, rounding=ROUND_CEILING) - CENT
    contract_cap = sum((contract.available_amount.quantize(CENT) for contract in selectable_contracts(account)), ZERO)
    payout = min(credit_cap, contract_cap)
    payback = (payout / payout_fraction).quantize(CENT, rounding=ROUND_HALF_UP)
    return payout if payback >= account.term_months * CENT else ZERO


def allocate_contracts_for_payout(account, target_payout):
    if target_payout == ZERO:
        return []
    remaining = target_payout
    allocations = []
    for contract in selectable_contracts(account):
        amount = min(remaining, contract.available_amount.quantize(CENT))
        allocations.append({"contract_id": contract.id, "payout_amount": amount})
        remaining -= amount
        if remaining == ZERO:
            return allocations
    raise Conflict("The target cannot be reached with the available contracts and selection limit.")
