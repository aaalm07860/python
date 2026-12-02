# Seeder Django POC

Seeder lets a customer see available credit, select contracts, preview the fee, and submit a Cash Kick. A staff reviewer can approve or reject it. Approval creates monthly installments for the customer's dashboard.

## Run locally

Use Python 3.14 for the same runtime as CI. On Debian or Ubuntu, the Python installation needs its matching `venv` package.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo
python manage.py changepassword seeder-demo
python manage.py changepassword seeder-reviewer
python manage.py runserver 127.0.0.1:8000
```

`seed_demo` creates one customer account, six sample contracts, and a staff reviewer. Set their passwords interactively with the commands above.

## Interactive Swagger UI

Open [Swagger UI](http://127.0.0.1:8000/docs/) with the Django server running. Expand `POST /api/token/`, choose **Try it out**, and execute it with your username and password. Copy the `access` JWT into **Authorize** without the Bearer prefix. Then expand any operation and choose **Try it out**. Use the reviewer account for staff review.

The [raw OpenAPI document](http://127.0.0.1:8000/openapi.json) is served from the same application. The Swagger UI uses that document and sends requests to the same host and port.

## Demo in Postman

1. Import [Seeder.postman_collection.json](docs/Seeder.postman_collection.json).
2. Enter the passwords in the local `customer_password` and `reviewer_password` variables. Check `base_url` points to the running server.
3. Run the JWT sign-in and refresh folder, then requests 01–09 in order on a freshly migrated and seeded database. Request 02 stores the contract IDs and request 05 stores the new Cash Kick ID for the remaining requests.
4. For a repeatable clean demo, use a separate database file with `SEEDER_DB_PATH`. Export the same path before migrating, seeding and starting the server.

The standalone **Account registration and logout** folder can be run separately. Set `registration_password`, then run **Register customer** followed by **Logout registered customer**; registration generates a fresh username and stores its tokens for the logout request.

[Demo walkthrough and explanation](docs/guide.md)

## JWT authentication

Send `POST /api/register/` with `username` and `password` to create a customer and receive `access` and `refresh` JWTs. New accounts start with `0.00` credit; credit must be provisioned separately. To sign out, send `POST /api/logout/` with the access JWT in the Bearer header and the user's refresh JWT in the JSON field `refresh`. Logout blacklists the refresh token, but an already-issued access token remains usable until its 15-minute expiry. Alternatively, send `POST /api/token/` with credentials to sign in, and send the refresh JWT to `POST /api/token/refresh/` for a new access JWT. Refresh tokens expire after one day. The Django admin uses its browser session login.

For multi-worker deployments or tokens that survive restarts, configure a stable, secret `DJANGO_SECRET_KEY` and optionally a separate `SEEDER_JWT_SIGNING_KEY`. Without either setting, each process generates a temporary signing key at startup. [Simple JWT settings](https://django-rest-framework-simplejwt.readthedocs.io/en/stable/settings.html)

## Verify

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python -m coverage run manage.py test
python -m coverage report
python -m coverage xml
```

The coverage gate requires 100% statement and branch coverage for the `funding` application and `seeder` project package. The coverage configuration omits tests and generated migrations.

## Design artifacts

Open the [database ER diagram](docs/db-design.md) and the [API sequence diagram](docs/api-design.md) in a Markdown preview with Mermaid support.

- Open [schema.dbml](docs/schema.dbml) in DbDiagram for the ERD.
- Import [openapi.json](docs/openapi.json) into Swagger Editor for the API contract.
- Use the [WBS and demo guide](docs/guide.md) to explain the design decisions and track review and integration steps.

## Django admin

After migrating, create a login using `python manage.py createsuperuser`. Start the server with the normal local setup command and open `http://127.0.0.1:8000/admin/`. WhiteNoise serves Django's bundled admin CSS and JavaScript with the default settings.

Admin provides account and contract management and read-only views of Cash Kicks, allocations, and payments. Use the review API for approvals and rejections so that balances and payment schedules are updated together.
