from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import Account, CashKick, CashKickContract, Contract, Payment
from .services import CENT, MAX_ALLOCATIONS, ZERO, installment_date


class RegisterInput(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, min_length=8, trim_whitespace=False)

    def validate_username(self, value):
        user_model = get_user_model()
        username = user_model.normalize_username(value)
        username_field = user_model._meta.get_field(user_model.USERNAME_FIELD)
        try:
            username_field.run_validators(username)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        if user_model.objects.filter(**{user_model.USERNAME_FIELD: username}).exists():
            raise serializers.ValidationError("A user with that username already exists.", code="unique")
        return username

    def validate(self, attrs):
        user_model = get_user_model()
        user = user_model(**{user_model.USERNAME_FIELD: attrs["username"]})
        try:
            password_validation.validate_password(attrs["password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = get_user_model().objects.create_user(
            username=validated_data["username"],
            password=validated_data["password"],
        )
        Account.objects.create(user=user, credit_limit=0)
        return user


class LogoutInput(serializers.Serializer):
    refresh = serializers.CharField()


class AllocationInput(serializers.Serializer):
    contract_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    payout_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=CENT)


class QuoteInput(serializers.Serializer):
    allocations = AllocationInput(many=True, allow_empty=False, max_length=MAX_ALLOCATIONS)

    def validate_allocations(self, allocations):
        ids = [allocation["contract_id"] for allocation in allocations]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Select each contract at most once.")
        return allocations


class CashKickActionInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=["preview", "create"], default="create")


class PreviewInput(QuoteInput):
    allocations = AllocationInput(many=True, required=False, max_length=MAX_ALLOCATIONS)
    target_payout = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=ZERO, required=False)

    def validate(self, attrs):
        if len(attrs) != 1:
            raise serializers.ValidationError("Provide either allocations or target_payout.")
        return attrs


class CreateInput(QuoteInput):
    name = serializers.CharField(max_length=100)
    request_key = serializers.UUIDField()


class ReviewInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=[CashKick.Status.APPROVED, CashKick.Status.REJECTED])


class QuoteOutput(serializers.Serializer):
    term_months = serializers.IntegerField()
    fee_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    payout_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    payback_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    fee_amount = serializers.DecimalField(max_digits=14, decimal_places=2)


class ContractOutput(serializers.ModelSerializer):
    financed_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    available_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    status = serializers.ChoiceField(choices=["available", "financed"])
    term_months = serializers.IntegerField(read_only=True)
    fee_rate = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)

    class Meta:
        model = Contract
        fields = (
            "id", "reference", "name", "payment_frequency", "payment_amount",
            "financed_amount", "available_amount", "status", "term_months", "fee_rate",
        )


class AllocationOutput(serializers.ModelSerializer):
    class Meta:
        model = CashKickContract
        fields = ("contract_id", "payout_amount")


class CashKickOutput(serializers.ModelSerializer):
    allocations = AllocationOutput(many=True)
    maturity_date = serializers.SerializerMethodField()

    class Meta:
        model = CashKick
        fields = (
            "id", "name", "status", "term_months", "fee_rate", "payout_amount",
            "payback_amount", "fee_amount", "created_at", "reviewed_at", "maturity_date", "allocations",
        )

    def get_maturity_date(self, cash_kick):
        if cash_kick.status == CashKick.Status.REJECTED:
            return None
        start = cash_kick.reviewed_at or cash_kick.created_at
        return installment_date(start.date(), cash_kick.term_months).isoformat()


class PaymentOutput(serializers.ModelSerializer):
    outstanding_amount = serializers.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        model = Payment
        fields = ("id", "cash_kick_id", "installment_number", "due_date", "amount", "status", "outstanding_amount")
