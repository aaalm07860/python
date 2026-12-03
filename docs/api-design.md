# Seeder API design

## API design in eight steps

| Step | Seeder design |
|---|---|
| 1. Break down the system | Customer checks credit, selects contracts, previews a quote, submits a Cash Kick, and checks its status. Staff reviews the request. Approval generates installments for the dashboard. |
| 2. Identify resources | Dashboard, Contract, Cash Kick, and Payment. Allocations are nested under a Cash Kick, and payments appear in the dashboard response. Manual selection and the payout slider use the same Cash Kick preview operation. |
| 3. Identify actions | Read the dashboard and contracts, suggest allocations, calculate a quote, submit an advance, list or view submissions, and approve or reject a request. |
| 4. Choose HTTP methods | `GET` reads data. `POST` previews a selection or creates a Cash Kick. `PATCH` applies a staff review decision. The review operation can generate installments, and its input is limited to an approval or rejection. |
| 5. Assign endpoints | Use collection paths such as `/api/contracts/` and `/api/cash-kicks/`. Use the integer path parameter `{id}` for a specific Cash Kick. |
| 6. Define request bodies | GET operations take no JSON body. Quote accepts allocations. Create adds `name` and a UUID `request_key`. Review accepts `status`. The token identifies the customer account. |
| 7. Define responses | Collections return arrays. Quote and detail return objects. A new submission returns `201 Created` and a `Location` header. A replay with the same key and payload returns `200 OK` with the existing record. |
| 8. Assemble in Swagger | Import `openapi.json` into Swagger Editor to inspect paths, request schemas, responses, and token authentication. |

## Request sequence

```mermaid
sequenceDiagram
    actor Customer
    participant API as Django REST API
    participant DB as SQLite
    actor Reviewer

    Customer->>API: POST /api/token/ with username and password
    API-->>Customer: 200 Access and refresh JWTs
    Note over Customer,API: Send the access JWT as a Bearer token on funding requests
    Customer->>API: GET /api/dashboard/ and GET /api/contracts/
    API->>DB: Read account credit and contract balances
    API-->>Customer: 200 Dashboard and contract data

    opt Customer uses the payout slider
        Customer->>API: POST /api/cash-kicks/ with preview action and target payout
        API-->>Customer: 200 Allocations and quote
    end

    Customer->>API: POST /api/cash-kicks/ with preview action and allocations
    API->>DB: Read eligibility and available balances
    API-->>Customer: 200 Fee, payout and payback

    Customer->>API: POST /api/cash-kicks/ with UUID request key
    API->>DB: In a transaction, check request key and revalidate balances
    alt New valid submission
        API->>DB: Save Cash Kick and allocations together
        API-->>Customer: 201 Under review and Location header
    else Replay with same key and payload
        API-->>Customer: 200 Existing Cash Kick
    else Balance conflict or key reused with different payload
        API-->>Customer: 409 Conflict
    end

    Customer->>API: GET /api/cash-kicks/
    API-->>Customer: 200 Account-owned Cash Kicks

    Reviewer->>API: PATCH /api/cash-kicks/{id}/
    alt Approved
        API->>DB: Save approval and create installments together
        API-->>Reviewer: 200 Approved
    else Rejected
        API->>DB: Save rejection and release balance holds
        API-->>Reviewer: 200 Rejected
    end

    Customer->>API: GET /api/dashboard/
    API-->>Customer: 200 Updated balances and payment schedule
```

## Endpoint contracts

| Method and path | JSON request body | Success response |
|---|---|---|
| `POST /api/register/` | `username`, `password` | `201` new customer and an `access` / `refresh` JWT pair. Creates an account with `0.00` credit. |
| `POST /api/logout/` | `refresh` | `205` and blacklists that refresh token. Requires the matching user's access JWT. |
| `POST /api/token/` | `username`, `password` | `200` object with `access` and `refresh` JWTs. |
| `POST /api/token/refresh/` | `refresh` | `200` object with a new `access` JWT. |
| `GET /api/dashboard/` | — | `200` dashboard object with credit, outstanding balance, next payment, and installments. |
| `GET /api/contracts/` | — | `200` array of account contracts with available and financed amounts. |
| `POST /api/cash-kicks/` | For preview, send `action: "preview"` with either `allocations` or `target_payout`. For submission, send `action: "create"`, `name`, `request_key`, and `allocations`. | `200` for preview or replay, `201` for a new Cash Kick. |
| `GET /api/cash-kicks/` | — | `200` array of account-owned Cash Kicks. |
| `GET /api/cash-kicks/{id}/` | — | `200` Cash Kick object with status, maturity date, and allocations. |
| `PATCH /api/cash-kicks/{id}/` | `status` as `approved` or `rejected` | `200` reviewed Cash Kick. Requires a staff token. |

### Quote example

Send this JSON to `POST /api/cash-kicks/`. Use the contract IDs returned by the contracts endpoint for your database.

```json
{
  "action": "preview",
  "allocations": [
    {"contract_id": 1, "payout_amount": "126722.64"},
    {"contract_id": 3, "payout_amount": "23277.36"}
  ]
}
```

The demo returns `200 OK` with this quote.

```json
{
  "allocations": [
    {"contract_id": 1, "payout_amount": "126722.64"},
    {"contract_id": 3, "payout_amount": "23277.36"}
  ],
  "selected_contract_count": 2,
  "quote": {
    "term_months": 12,
    "fee_rate": "12.00",
    "payout_amount": "150000.00",
    "payback_amount": "170454.55",
    "fee_amount": "20454.55"
  }
}
```

## Mapping to the design screens

- Home uses the dashboard for available credit and payment rows. Cash Acceleration reuses the dashboard terms and loads the selected tab from the contracts or Cash Kicks collection. Sync Now can refetch the contract list from the local database.
- New Cash Kick reads the contract list for row amounts, term and fee. The dashboard's `maximum_payout` is the slider ceiling. The slider uses net payout and prioritizes the largest available contract balances. Reset sends `target_payout: "0.00"` or an empty allocations list.
- Review Your Credit uses the preview response. The naming modal submits the quoted allocations and name with a request UUID. The result starts as `under_review`, displayed as Pending in My Cash Kicks. The list returns maturity, payout, payback and rate.
- At the documented 12% fee basis, the review example returns a payout of $150,000.00 and payback of $170,454.55. The earlier three-contract mockup shows inconsistent sample amounts. The API uses one consistent formula.

## Auth and error responses

Every funding endpoint requires the `Authorization: Bearer <access>` header, except registration, sign-in, and refresh. Registration validates the normalized Django username and creates the user and a zero-credit account; credit must be provisioned separately. Logout requires both a valid access JWT and the matching refresh JWT. It blacklists the refresh JWT, while any already-issued access JWT remains valid until its 15-minute expiry. Refresh uses the refresh JWT in the JSON body. Invalid input returns `400`, missing or invalid authentication returns `401`, and review without staff access or logout with another user's token returns `403`. An unavailable account or Cash Kick returns `404`. Balance conflicts, conflicting UUID reuse, and attempts to reverse a completed review return `409`.

**Demo explanation.** A quote previews the calculation. On submission, the server checks ownership and balances again. Retrying with the same request key and payload returns the existing Cash Kick. Approval adds installments to the dashboard. Rejection releases the reserved credit.

[Editable API board](seeder-api-miro.drawio) · [API board PDF](seeder-api-miro.pdf) · [Swagger Editor import file](openapi.json) · [Postman collection](Seeder.postman_collection.json) · [Database ER diagram](db-design.md)
