from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.reverse import reverse
from rest_framework.views import APIView
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from .models import Payment
from .serializers import (
    AllocationInput,
    CashKickActionInput,
    CashKickOutput,
    ContractOutput,
    CreateInput,
    LogoutInput,
    PaymentOutput,
    PreviewInput,
    QuoteOutput,
    RegisterInput,
    ReviewInput,
)
from .services import (
    ZERO,
    account_for,
    allocate_contracts_for_payout,
    available_credit,
    contracts_with_balances,
    create_cash_kick,
    maximum_payout,
    quote,
    review_cash_kick,
)


class RegistrationView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @transaction.atomic
    def post(self, request):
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


class LogoutView(APIView):
    def post(self, request):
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


class DashboardView(APIView):
    def get(self, request):
        account = account_for(request.user)
        credit = available_credit(account)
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
            "available_credit": format(credit, ".2f"),
            "maximum_payout": format(maximum_payout(account, credit), ".2f"),
            "term_months": account.term_months,
            "fee_rate": format(account.fee_rate, ".2f"),
            "outstanding_amount": format(outstanding, ".2f"),
            "next_payment": PaymentOutput(upcoming[0]).data if upcoming else None,
            "payments": PaymentOutput(payments, many=True).data,
        }, headers={"Cache-Control": "no-store"})


class ContractListView(APIView):
    def get(self, request):
        account = account_for(request.user)
        rows = contracts_with_balances(account)
        for row in rows:
            row.available_amount = max(ZERO, row.financeable_amount - row.financed_amount)
            row.status = "available" if row.available_amount else "financed"
            row.term_months = account.term_months
            row.fee_rate = account.fee_rate
        return Response(ContractOutput(rows, many=True).data)


class CashKickCollectionView(APIView):
    def get(self, request):
        rows = account_for(request.user).cash_kicks.prefetch_related("allocations")
        return Response(CashKickOutput(rows, many=True).data)

    def post(self, request):
        action = CashKickActionInput(data=request.data)
        action.is_valid(raise_exception=True)
        account = account_for(request.user)
        if action.validated_data["action"] == "preview":
            return self.preview(request, account)

        serializer = CreateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        cash_kick, created = create_cash_kick(account, **serializer.validated_data)
        return Response(
            CashKickOutput(cash_kick).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            headers={"Location": reverse("cash-kick-detail", args=[cash_kick.pk], request=request)},
        )

    def preview(self, request, account):
        serializer = PreviewInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        selection = serializer.validated_data
        if "target_payout" in selection:
            allocations = allocate_contracts_for_payout(account, selection["target_payout"])
        else:
            allocations = selection["allocations"]
        return Response({
            "allocations": AllocationInput(allocations, many=True).data,
            "selected_contract_count": len(allocations),
            "quote": QuoteOutput(quote(account, allocations)).data,
        })


class CashKickDetailView(APIView):
    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsAdminUser()]
        return super().get_permissions()

    def get(self, request, pk):
        cash_kick = get_object_or_404(account_for(request.user).cash_kicks, pk=pk)
        return Response(CashKickOutput(cash_kick).data)

    def patch(self, request, pk):
        serializer = ReviewInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(CashKickOutput(review_cash_kick(pk, **serializer.validated_data)).data)
