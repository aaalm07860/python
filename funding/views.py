from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.reverse import reverse
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from .models import Payment
from .serializers import (
    AllocationInput,
    AutoSelectInput,
    CashKickOutput,
    ContractOutput,
    CreateInput,
    LogoutInput,
    PaymentOutput,
    QuoteInput,
    QuoteOutput,
    RegisterInput,
    ReviewInput,
)
from .services import (
    ZERO,
    account_for,
    auto_select,
    available_credit,
    contracts_with_balances,
    create_cash_kick,
    quote,
    review_cash_kick,
)

#hello
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def register(request):
    serializer = RegisterInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    refresh = RefreshToken.for_user(user)
    return Response(
        {
            "id": user.pk,
            "username": user.get_username(),
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    serializer = LogoutInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        refresh = RefreshToken(serializer.validated_data["refresh"])
    except TokenError as exc:
        raise ValidationError({"refresh": "Invalid or expired refresh token."}) from exc
    if str(refresh.get(api_settings.USER_ID_CLAIM)) != str(request.user.pk):
        raise PermissionDenied("The refresh token does not belong to the authenticated user.")
    refresh.blacklist()
    return Response(status=status.HTTP_205_RESET_CONTENT)


@api_view(["GET"])
def dashboard(request):
    account = account_for(request.user)
    payments = list(Payment.objects.filter(cash_kick__account=account))
    upcoming = [payment for payment in payments if payment.status == Payment.Status.UPCOMING]
    outstanding = sum((payment.amount for payment in upcoming), ZERO)
    remaining = outstanding
    for payment in payments:
        if payment.status == Payment.Status.UPCOMING:
            remaining -= payment.amount
        payment.outstanding_amount = remaining
    return Response({
        "currency": "USD",
        "credit_limit": format(account.credit_limit, ".2f"),
        "available_credit": format(available_credit(account), ".2f"),
        "term_months": account.term_months,
        "fee_rate": format(account.fee_rate, ".2f"),
        "outstanding_amount": format(outstanding, ".2f"),
        "next_payment": PaymentOutput(upcoming[0]).data if upcoming else None,
        "payments": PaymentOutput(payments, many=True).data,
    }, headers={"Cache-Control": "no-store"})


@api_view(["GET"])
def contracts(request):
    rows = contracts_with_balances(account_for(request.user))
    for row in rows:
        row.available_amount = max(ZERO, row.financeable_amount - row.financed_amount)
        row.status = "available" if row.available_amount else "financed"
    return Response(ContractOutput(rows, many=True).data)


@api_view(["POST"])
def quote_cash_kick(request):
    serializer = QuoteInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response(QuoteOutput(quote(account_for(request.user), **serializer.validated_data)).data)


@api_view(["GET", "POST"])
def cash_kicks(request):
    account = account_for(request.user)
    if request.method == "GET":
        return Response(CashKickOutput(account.cash_kicks.prefetch_related("allocations"), many=True).data)
    serializer = CreateInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    cash_kick, created = create_cash_kick(account, **serializer.validated_data)
    return Response(
        CashKickOutput(cash_kick).data,
        status=201 if created else 200,
        headers={"Location": reverse("cash-kick-detail", args=[cash_kick.pk], request=request)},
    )


@api_view(["GET"])
def cash_kick_detail(request, pk):
    cash_kick = get_object_or_404(account_for(request.user).cash_kicks, pk=pk)
    return Response(CashKickOutput(cash_kick).data)


@api_view(["POST"])
@permission_classes([IsAdminUser])
def review(request, pk):
    serializer = ReviewInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response(CashKickOutput(review_cash_kick(pk, **serializer.validated_data)).data)


@api_view(["POST"])
def auto_select_contracts(request):
    serializer = AutoSelectInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    account = account_for(request.user)
    allocations = auto_select(account, **serializer.validated_data)
    return Response({
        "allocations": AllocationInput(allocations, many=True).data,
        "quote": QuoteOutput(quote(account, allocations)).data,
    })
