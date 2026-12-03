from datetime import timedelta
from decimal import Decimal
from io import StringIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .models import Account, Contract, Payment
from .services import installment_date


class FundingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.customer = get_user_model().objects.get(username="seeder-demo")
        cls.reviewer = get_user_model().objects.get(username="seeder-reviewer")
        cls.account = Account.objects.get(user=cls.customer)
        cls.first, cls.second = list(cls.account.contracts.order_by("id"))[::2][:2]
        other_user = get_user_model().objects.create_user("other", password="a-local-testing-password")
        cls.other = Account.objects.create(user=other_user, credit_limit="100.00")
        cls.foreign = Contract.objects.create(
            account=cls.other, reference="private", name="Private contract",
            payment_amount="10.00", financeable_amount="100.00",
        )

    def setUp(self):
        self.client = self.as_user(self.customer)
        self.staff = self.as_user(self.reviewer)
        self.allocations = [
            {"contract_id": self.first.pk, "payout_amount": "126722.64"},
            {"contract_id": self.second.pk, "payout_amount": "23277.36"},
        ]

    def as_user(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
        return client

    def submit(self, **changes):
        data = {"name": "First advance", "request_key": str(uuid4()), "allocations": self.allocations}
        return self.client.post("/api/cash-kicks/", data | changes, format="json")

    def test_golden_path(self):
        dashboard = self.client.get("/api/dashboard/").json()
        self.assertEqual(dashboard["available_credit"], "880000.00")
        self.assertEqual(dashboard["payments"], [])
        self.assertIsNone(dashboard["next_payment"])
        contracts = self.client.get("/api/contracts/").json()
        self.assertEqual(len(contracts), 6)
        self.assertEqual(contracts[0]["status"], "available")
        self.assertEqual(contracts[0]["term_months"], 12)
        self.assertEqual(contracts[0]["fee_rate"], "12.00")
        preview = self.client.post("/api/cash-kicks/", {"action": "preview", "allocations": self.allocations}, format="json")
        self.assertEqual(preview.json()["quote"]["payback_amount"], "170454.55")
        self.assertEqual(preview.json()["quote"]["fee_amount"], "20454.55")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.json()["selected_contract_count"], 2)
        self.assertEqual(self.client.get("/api/cash-kicks/").json(), [])
        created = self.submit(action="create", allocations=preview.json()["allocations"])
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.json()["status"], "under_review")
        self.assertIsNotNone(created.json()["maturity_date"])
        pk = created.json()["id"]
        self.assertTrue(created["Location"].endswith(f"/api/cash-kicks/{pk}/"))
        self.assertEqual(self.client.get(f"/api/cash-kicks/{pk}/").json(), created.json())
        self.assertEqual(self.client.get("/api/cash-kicks/").json(), [created.json()])
        self.assertEqual(self.client.get("/api/contracts/").json()[0]["status"], "financed")
        self.assertEqual(self.client.get("/api/dashboard/").json()["available_credit"], "709545.45")
        url = f"/api/cash-kicks/{pk}/"
        self.assertEqual(self.client.patch(url, {"status": "approved"}, format="json").status_code, 403)
        for _ in range(2):
            result = self.staff.patch(url, {"status": "approved"}, format="json")
            self.assertEqual(result.json()["status"], "approved")
        self.assertEqual(self.staff.patch(url, {"status": "rejected"}, format="json").status_code, 409)
        self.assertEqual(Payment.objects.count(), 12)
        self.assertEqual(result.json()["maturity_date"], Payment.objects.last().due_date.isoformat())
        self.assertEqual(sum(Payment.objects.values_list("amount", flat=True)), Decimal("170454.55"))
        Payment.objects.filter(installment_number=1).update(status=Payment.Status.PAID)
        dashboard = self.client.get("/api/dashboard/").json()
        self.assertEqual(dashboard["next_payment"]["installment_number"], 2)
        self.assertEqual(dashboard["payments"][-1]["outstanding_amount"], "0.00")

    def test_replay_and_rejection_release_hold(self):
        key = str(uuid4())
        created = self.submit(request_key=key)
        replayed = self.submit(request_key=key, allocations=list(reversed(self.allocations)))
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed.json()["id"], created.json()["id"])
        self.assertEqual(self.submit(request_key=key, name="Different").status_code, 409)
        self.assertEqual(self.submit().status_code, 409)
        url = f'/api/cash-kicks/{created.json()["id"]}/'
        rejected = self.staff.patch(url, {"status": "rejected"}, format="json")
        self.assertEqual(rejected.status_code, 200)
        self.assertIsNone(rejected.json()["maturity_date"])
        self.assertEqual(self.client.get("/api/dashboard/").json()["available_credit"], "880000.00")
        self.assertEqual(self.submit().status_code, 201)

    def test_invalid_and_out_of_scope_requests(self):
        self.assertEqual(APIClient().get("/api/dashboard/").status_code, 401)
        self.assertEqual(self.staff.get("/api/dashboard/").status_code, 404)
        self.assertEqual(self.staff.patch("/api/cash-kicks/999/", {"status": "approved"}, format="json").status_code, 404)
        self.assertEqual(self.submit(allocations=[]).status_code, 400)
        self.assertEqual(self.submit(allocations=[self.allocations[0]] * 2).status_code, 400)
        foreign = [{"contract_id": self.foreign.pk, "payout_amount": "1.00"}]
        self.assertEqual(self.submit(allocations=foreign).status_code, 400)
        other_client = self.as_user(self.other.user)
        self.assertEqual(other_client.post(
            "/api/cash-kicks/", {"action": "preview", "allocations": [{"contract_id": self.foreign.pk, "payout_amount": "100.00"}]},
            format="json",
        ).status_code, 409)
        pk = self.submit().json()["id"]
        self.assertEqual(other_client.get(f"/api/cash-kicks/{pk}/").status_code, 404)
        self.assertEqual(other_client.get("/api/cash-kicks/").json(), [])

    def test_slider_preview_and_seed_repeatability(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(self.account.contracts.count(), 6)
        url = "/api/cash-kicks/"
        result = self.client.post(url, {"action": "preview", "target_payout": "150000.00"}, format="json")
        self.assertEqual(result.json()["quote"]["payout_amount"], "150000.00")
        self.assertEqual(self.submit(allocations=result.json()["allocations"]).status_code, 201)
        self.assertEqual(self.client.post(url, {"action": "preview", "target_payout": "500000.00"}, format="json").status_code, 409)

    def test_month_end(self):
        from datetime import date

        start = date(2024, 1, 31)
        self.assertEqual(installment_date(start, 1), date(2024, 2, 29))
        self.assertEqual(installment_date(start, 2), date(2024, 3, 31))

    def test_unexpected_exceptions_are_left_to_django(self):
        from .errors import exception_handler

        self.assertIsNone(exception_handler(RuntimeError("Unexpected error"), {}))


    def test_payout_must_cover_every_installment(self):
        tiny = [{"contract_id": self.first.pk, "payout_amount": "0.01"}]
        preview = self.client.post("/api/cash-kicks/", {"action": "preview", "allocations": tiny}, format="json")
        self.assertEqual(preview.status_code, 400)
        self.assertEqual(self.submit(allocations=tiny).status_code, 400)
        self.assertEqual(self.account.cash_kicks.count(), 0)

        minimum = [{"contract_id": self.first.pk, "payout_amount": "0.11"}]
        created = self.submit(allocations=minimum)
        self.assertEqual(created.status_code, 201)
        url = f'/api/cash-kicks/{created.json()["id"]}/'
        self.assertEqual(self.staff.patch(url, {"status": "approved"}, format="json").status_code, 200)
        self.assertEqual(list(Payment.objects.values_list("amount", flat=True)), [Decimal("0.02")] + [Decimal("0.01")] * 11)

    def test_wsgi_entrypoint(self):
        from django.core.handlers.wsgi import WSGIHandler
        from seeder.wsgi import application

        self.assertIsInstance(application, WSGIHandler)

    def test_admin_lists_funding_models_and_protects_transaction_records(self):
        from django.test import Client
        from django.urls import reverse

        created = self.submit()
        self.assertEqual(created.status_code, 201)
        user = get_user_model().objects.create_superuser("admin-test")
        client = Client()
        self.assertEqual(client.get(reverse("admin:index")).status_code, 302)
        client.force_login(user)
        for model in ("account", "contract", "cashkick", "cashkickcontract", "payment"):
            with self.subTest(model=model):
                self.assertEqual(client.get(reverse(f"admin:funding_{model}_changelist")).status_code, 200)
        pk = created.json()["id"]
        detail = reverse("admin:funding_cashkick_change", args=[pk])
        self.assertEqual(client.get(detail).status_code, 200)
        self.assertEqual(client.post(detail, {"status": "approved"}).status_code, 403)
        self.assertEqual(client.get(reverse("admin:funding_cashkick_add")).status_code, 403)
        self.assertEqual(client.get(reverse("admin:funding_cashkick_delete", args=[pk])).status_code, 403)


    def test_slider_preview_prioritizes_larger_available_balances(self):
        account = Account.objects.get(pk=self.account.pk)
        for contract in account.contracts.all():
            contract.financeable_amount = Decimal("1.00")
            contract.save(update_fields=["financeable_amount"])
        Contract.objects.bulk_create([
            Contract(
                account=account, reference=f"small-{index}", name="Small contract",
                payment_amount=Decimal("1.00"), financeable_amount=Decimal("1.00"),
            )
            for index in range(100)
        ])
        largest = Contract.objects.create(
            account=account, reference="large", name="Large contract",
            payment_amount=Decimal("500.00"), financeable_amount=Decimal("500.00"),
        )
        response = self.client.post(
            "/api/cash-kicks/", {"action": "preview", "target_payout": "500.00"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["allocations"], [
            {"contract_id": largest.pk, "payout_amount": "500.00"}
        ])


    def test_jwt_login_refresh_and_api_access(self):
        password = "test-only-jwt-password"
        self.customer.set_password(password)
        self.customer.save(update_fields=["password"])
        client = APIClient()
        login = client.post(
            "/api/token/", {"username": self.customer.username, "password": password}, format="json"
        )
        self.assertEqual(login.status_code, 200)
        tokens = login.json()
        dashboard = "/api/dashboard/"
        self.assertEqual(client.get(dashboard, HTTP_AUTHORIZATION=f"Bearer {tokens['access']}").status_code, 200)
        refreshed = client.post("/api/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(
            client.get(dashboard, HTTP_AUTHORIZATION=f"Bearer {refreshed.json()['access']}").status_code, 200
        )
        self.assertEqual(
            client.post("/api/token/refresh/", {"refresh": tokens["access"]}, format="json").status_code, 401
        )
        self.assertEqual(
            client.post("/api/token/", {"username": self.customer.username, "password": "wrong"}, format="json").status_code,
            401,
        )

    def test_registration_creates_zero_credit_account_and_returns_jwts(self):
        client = APIClient()
        response = client.post(
            "/api/register/",
            {"username": "new-customer", "password": "test-registration-password"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(set(response.data), {"id", "username", "access", "refresh"})
        user = get_user_model().objects.get(username="new-customer")
        self.assertTrue(user.check_password("test-registration-password"))
        self.assertEqual(Account.objects.get(user=user).credit_limit, Decimal("0.00"))
        self.assertEqual(
            client.get(
                "/api/contracts/",
                HTTP_AUTHORIZATION=f"Bearer {response.data['access']}",
            ).json(),
            [],
        )
        self.assertEqual(
            client.post(
                "/api/token/refresh/",
                {"refresh": response.data["refresh"]},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(
            client.post(
                "/api/register/",
                {"username": "new-customer", "password": "test-registration-password"},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/api/register/",
                {"username": "short-password", "password": "short"},
                format="json",
            ).status_code,
            400,
        )

    @override_settings(
        AUTH_PASSWORD_VALIDATORS=[
            {
                "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
                "OPTIONS": {"min_length": 12},
            }
        ]
    )
    def test_registration_uses_configured_password_validators(self):
        response = APIClient().post(
            "/api/register/",
            {"username": "weak-password", "password": "only-eight"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data["error"]["details"])

    def test_logout_blacklists_only_the_current_users_refresh_token(self):
        client = self.as_user(self.customer)
        other_refresh = str(RefreshToken.for_user(self.other.user))
        self.assertEqual(
            client.post("/api/logout/", {"refresh": other_refresh}, format="json").status_code,
            403,
        )

        refresh = RefreshToken.for_user(self.customer)
        response = client.post(
            "/api/logout/",
            {"refresh": str(refresh)},
            format="json",
        )
        self.assertEqual(response.status_code, 205)
        self.assertIsNone(response.data)
        self.assertEqual(
            client.post(
                "/api/token/refresh/",
                {"refresh": str(refresh)},
                format="json",
            ).status_code,
            401,
        )
        self.assertEqual(client.get("/api/dashboard/").status_code, 200)
        self.assertEqual(
            client.post(
                "/api/logout/",
                {"refresh": str(refresh)},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            APIClient().post("/api/logout/", {"refresh": str(refresh)}, format="json").status_code,
            401,
        )

    def test_funding_routes_require_valid_access_jwt(self):
        client = APIClient()
        routes = {
            "get": ["/api/dashboard/", "/api/contracts/", "/api/cash-kicks/", "/api/cash-kicks/1/"],
            "post": ["/api/cash-kicks/"],
            "patch": ["/api/cash-kicks/1/"],
        }
        for method, paths in routes.items():
            for path in paths:
                with self.subTest(method=method, path=path):
                    self.assertEqual(getattr(client, method)(path).status_code, 401)

        expired = AccessToken.for_user(self.customer)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        refresh = RefreshToken.for_user(self.customer)
        access = AccessToken.for_user(self.customer)
        for header in ("Token old-drf-token", f"Bearer {refresh}", f"Bearer {expired}", f"Token {access}"):
            response = client.get("/api/dashboard/", HTTP_AUTHORIZATION=header)
            self.assertEqual(response.status_code, 401)
            self.assertTrue(response["WWW-Authenticate"].startswith("Bearer"))

    def test_admin_login_assets_are_served_with_debug_disabled(self):
        from django.test import Client, override_settings

        with override_settings(DEBUG=False):
            client = Client()
            page = client.get("/admin/login/")
            for asset, mime_type in (
                ("css/base.css", "text/css"),
                ("css/login.css", "text/css"),
                ("js/theme.js", "text/javascript"),
            ):
                url = f"/static/admin/{asset}"
                with self.subTest(asset=asset):
                    self.assertContains(page, url)
                    response = client.get(url)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(response["Content-Type"].split(";")[0], (mime_type, "application/javascript"))
                    response.close()


    def test_registration_validates_normalized_username(self):
        client = APIClient()
        password = "audit-only-strong-password"
        for username, expected in (
            ("two words", 400),
            ("Funding-demo", 201),
            ("Ｆunding-demo", 400),
        ):
            with self.subTest(username=username):
                response = client.post(
                    "/api/register/", {"username": username, "password": password}, format="json"
                )
                self.assertEqual(response.status_code, expected)
                if expected == 400:
                    self.assertIn("username", response.data["error"]["details"])
        users = get_user_model().objects
        self.assertFalse(users.filter(username="two words").exists())
        self.assertEqual(users.filter(username="Funding-demo").count(), 1)

    def test_swagger_serves_assets_and_documents_every_api_operation(self):
        import json

        from django.test import Client
        from django.urls import get_resolver, reverse

        client = Client(HTTP_HOST="localhost")
        page = client.get(reverse("swagger-ui"))
        schema_url = reverse("openapi-schema")
        self.assertContains(page, schema_url)
        asset_path = "/static/drf_spectacular_sidecar/swagger-ui-dist/"
        for filename in ("swagger-ui.css", "swagger-ui-bundle.js"):
            self.assertContains(page, asset_path + filename)
            with self.subTest(asset=filename):
                asset = client.get(asset_path + filename)
                self.assertEqual(asset.status_code, 200)
                asset.close()
        response = client.get(schema_url)
        self.assertEqual(response.status_code, 200)
        spec = json.loads(b"".join(response.streaming_content))
        self.assertEqual(spec["servers"], [{"url": "/"}])
        self.assertEqual(spec["components"]["securitySchemes"]["BearerAuth"]["scheme"], "bearer")
        documented = {
            (path, method)
            for path, operations in spec["paths"].items()
            for method in operations
            if method in {"get", "post", "patch"}
        }
        actual = {
            ("/" + str(route.pattern).replace("<int:pk>", "{id}"), method)
            for route in get_resolver().url_patterns
            if str(route.pattern).startswith("api/")
            for method in ("get", "post", "patch")
            if hasattr(route.callback.cls, method)
        }
        self.assertEqual(documented, actual)
        for retired_path in (
            "/api/contracts/auto-select/", "/api/cash-kicks/quote/", "/api/cash-kicks/1/review/",
        ):
            with self.subTest(retired_path=retired_path):
                self.assertEqual(client.post(retired_path).status_code, 404)


    def test_cash_kick_preview_reset_and_slider_limit(self):
        url = "/api/cash-kicks/"
        for selection in ({"allocations": []}, {"target_payout": "0.00"}):
            reset = self.client.post(url, {"action": "preview", **selection}, format="json")
            self.assertEqual(reset.status_code, 200)
            self.assertEqual(reset.json()["selected_contract_count"], 0)
            self.assertEqual(reset.json()["quote"]["fee_rate"], "0.00")
            self.assertEqual(reset.json()["quote"]["payout_amount"], "0.00")
        self.assertEqual(self.client.post(url, {"action": "preview"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {
            "action": "preview", "target_payout": "1.00", "allocations": [],
        }, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"action": "unknown"}, format="json").status_code, 400)
        dashboard = self.client.get("/api/dashboard/").json()
        maximum = self.client.post(url, {
            "action": "preview", "target_payout": dashboard["maximum_payout"],
        }, format="json")
        self.assertEqual(maximum.status_code, 200)
        self.assertEqual(maximum.json()["quote"]["payout_amount"], dashboard["maximum_payout"])
        self.assertEqual(self.account.cash_kicks.count(), 0)
        self.assertEqual(self.as_user(self.other.user).get("/api/dashboard/").json()["maximum_payout"], "88.00")
        Account.objects.filter(pk=self.other.pk).update(credit_limit=0)
        self.assertEqual(self.as_user(self.other.user).get("/api/dashboard/").json()["maximum_payout"], "0.00")
