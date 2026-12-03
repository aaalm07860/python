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
    path("api/register/", views.RegistrationView.as_view(), name="register"),
    path("api/logout/", views.LogoutView.as_view(), name="logout"),
    path("api/token/", TokenObtainPairView.as_view(), name="api-token"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("api/dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("api/contracts/", views.ContractListView.as_view(), name="contracts"),
    path("api/cash-kicks/", views.CashKickCollectionView.as_view(), name="cash-kicks"),
    path("api/cash-kicks/<int:pk>/", views.CashKickDetailView.as_view(), name="cash-kick-detail"),
]
