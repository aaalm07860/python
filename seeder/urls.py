from django.contrib import admin
from django.urls import path
from django.views.generic import TemplateView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from funding import views

from .openapi import schema

urlpatterns = [
    path("admin/", admin.site.urls),
    path("docs/", TemplateView.as_view(template_name="funding/swagger.html"), name="swagger-ui"),
    path("openapi.json", schema, name="openapi-schema"),
    path("api/register/", views.register, name="register"),
    path("api/logout/", views.logout, name="logout"),
    path("api/token/", TokenObtainPairView.as_view(), name="api-token"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("api/dashboard/", views.dashboard, name="dashboard"),
    path("api/contracts/", views.contracts, name="contracts"),
    path("api/contracts/auto-select/", views.auto_select_contracts, name="auto-select-contracts"),
    path("api/cash-kicks/quote/", views.quote_cash_kick, name="cash-kick-quote"),
    path("api/cash-kicks/", views.cash_kicks, name="cash-kicks"),
    path("api/cash-kicks/<int:pk>/", views.cash_kick_detail, name="cash-kick-detail"),
    path("api/cash-kicks/<int:pk>/review/", views.review, name="cash-kick-review"),
]
