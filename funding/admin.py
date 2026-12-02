from django.contrib import admin

from .models import Account, CashKick, CashKickContract, Contract, Payment


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("user", "credit_limit", "term_months", "fee_rate")
    search_fields = ("user__username",)
    list_select_related = ("user",)


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ("reference", "name", "account", "payment_amount", "financeable_amount")
    search_fields = ("reference", "name", "account__user__username")
    list_filter = ("payment_frequency",)
    list_select_related = ("account",)


class FundingRecordAdmin(admin.ModelAdmin):
    """Keep transaction records viewable through admin and writable through their workflows."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CashKick)
class CashKickAdmin(FundingRecordAdmin):
    list_display = ("name", "account", "status", "payout_amount", "payback_amount", "created_at")
    search_fields = ("name", "account__user__username")
    list_filter = ("status",)
    list_select_related = ("account",)


@admin.register(CashKickContract)
class CashKickContractAdmin(FundingRecordAdmin):
    list_display = ("cash_kick", "contract", "payout_amount")
    search_fields = ("cash_kick__name", "contract__name", "contract__reference")
    list_select_related = ("cash_kick", "contract")


@admin.register(Payment)
class PaymentAdmin(FundingRecordAdmin):
    list_display = ("cash_kick", "installment_number", "due_date", "amount", "status")
    search_fields = ("cash_kick__name",)
    list_filter = ("status", "due_date")
    list_select_related = ("cash_kick",)
