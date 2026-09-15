# StockWise — Authentication & Authorization Design

## 1. Authentication Architecture

### 1.1 Password Security
- **Algorithm:** **Argon2id** (`pwdlib[argon2]` / `argon2-cffi`) with memory-hard parameters.
- **Validation:** Minimum 8 characters, complexity enforced via Pydantic schemas. Passwords are never logged or returned in API responses.

### 1.2 Token Lifecycle (JWT + Refresh Rotation)
- **Access Token (JWT):**
  - Signed with `HS256` using `JWT_SECRET_KEY` from environment variables.
  - Short-lived: **15 minutes** (`ACCESS_TOKEN_EXPIRE_MINUTES=15`).
  - Claims: `sub` (user UUID), `business_id`, `role` (`admin` | `manager` | `staff`), `jti` (unique token UUID), `exp`, `iat`.
  - Sent by the client in `Authorization: Bearer <token>`.
- **Refresh Token:**
  - Cryptographically random opaque token (`secrets.token_urlsafe(48)`), valid for **7 days**.
  - Stored in PostgreSQL `refresh_tokens` as a **SHA-256 hash** (`token_hash`), linked to `user_id`, `business_id`, and `family_id`.
  - Delivered via `HttpOnly`, `SameSite=Lax`, `Secure` (when `APP_ENV=production`) cookie (`stockwise_refresh_token`, `path=/api/v1/auth`). `POST /auth/refresh` and `POST /auth/logout` also accept an optional JSON body `refresh_token` fallback for non-cookie API clients; browser SPAs must rely exclusively on the `HttpOnly` cookie and never store tokens in `localStorage`.
  - **Rotation & Reuse Detection:** Every `POST /auth/refresh` locks the token row (`SELECT ... FOR UPDATE`), invalidates the presented refresh token (`revoked_at = now()`, `replaced_by_id = new_id`), and issues a replacement in the same `family_id`. If a previously revoked refresh token is reused, the entire `family_id` is revoked immediately (`TOKEN_REUSE_DETECTED`) and audited.

### 1.3 Logout & Immediate Revocation
- `POST /auth/logout` revokes the refresh token in PostgreSQL **and** writes the current access token's `jti` to Redis with a TTL equal to the remaining access token lifetime (≤ 15 minutes).
- `get_current_user` checks Redis for `revoked_jti:{jti}` on every authenticated request, ensuring logout takes effect immediately.

### 1.4 Rate Limiting
- Redis-backed fixed-window rate limiting (`app/core/rate_limit.py`) using SHA-256 hashed account identifiers (no plaintext emails or passwords stored in Redis keys) and configurable thresholds:
  - `POST /api/v1/auth/login`: `LOGIN_RATE_LIMIT_IP_MAX` (default 20) per IP and `LOGIN_RATE_LIMIT_ACCOUNT_MAX` (default 10) per account hash within `LOGIN_RATE_LIMIT_WINDOW_SECONDS` (default 300s).
  - `POST /api/v1/auth/forgot-password`: `FORGOT_PASSWORD_RATE_LIMIT_IP_MAX` (default 10) per IP and `FORGOT_PASSWORD_RATE_LIMIT_ACCOUNT_MAX` (default 5) per account hash within `PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS` (default 900s).
  - `POST /api/v1/auth/reset-password`: `RESET_PASSWORD_RATE_LIMIT_IP_MAX` (default 10) per IP within `PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS` (default 900s).
  - Exceeded limits return `429 RATE_LIMIT_EXCEEDED` with a `Retry-After` header without leaking account existence. `RATE_LIMIT_FAIL_OPEN` controls behavior if Redis is unreachable.

### 1.5 CSRF Defense for Cookie-Authenticated Endpoints
- `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` are the only endpoints that read the HttpOnly `stockwise_refresh_token` cookie.
- When `stockwise_refresh_token` is present, `_verify_cookie_csrf` enforces:
  1. **Origin / Referer validation** against `BACKEND_CORS_ORIGINS` (and rejects requests missing both `Origin` and `Referer` when `APP_ENV=production`).
  2. **Double-submit CSRF token validation**: `/auth/login` and `/auth/refresh` set a readable `stockwise_csrf_token` cookie (`SameSite=Lax`, `Secure` in production), and Axios attaches `X-CSRF-Token` on `/auth/refresh` and `/auth/logout` requests.

### 1.6 Password Reset & SMTP Delivery
- When `SMTP_ENABLED=true` and `CELERY_ENABLED=true`, `send_password_reset_email` enqueues `stockwise.send_email` (`app/tasks/notifications.py`) on Redis (`CELERY_BROKER_URL`) for execution by `celery-worker` with `acks_late=True` and exponential backoff retries (`max_retries=3`) on transient SMTP/network errors.
- When `SMTP_ENABLED=true` and `CELERY_ENABLED=false`, email is dispatched directly via `asyncio.to_thread(send_email_sync, ...)`.
- In both SMTP-enabled modes, `dev_reset_token` is suppressed (`null`), and broker/SMTP failures raise `503 EMAIL_DELIVERY_FAILED` without logging reset tokens or passwords.
- When `SMTP_ENABLED=false` in `development`, `dev_reset_token` is returned for local testing; in `production`, `dev_reset_token` is always `null`.

---

## 2. Role-Based Access Control (RBAC) Matrix

Authorization is enforced on the **backend** using FastAPI dependencies (`require_roles(["admin", "manager"])`). Frontend route/menu hiding is strictly a UX convenience.

| Module / Action | Admin | Manager | Staff |
| :--- | :---: | :---: | :---: |
| **Business Setup & Settings** (`PATCH /settings`, logo) | Yes | No | No |
| **Employee Management** (`/employees/*`) | Yes | No | No |
| **Audit Logs** (`GET /audit-logs`) | Yes | No | No |
| **Products & Categories** (View / Search) | Yes | Yes | Yes |
| **Products & Categories** (Create / Edit / Archive) | Yes | Yes | No |
| **Inventory** (View stock levels) | Yes | Yes | Yes |
| **Inventory** (Adjustments, Valuation, Movement Ledger) | Yes | Yes | No |
| **Suppliers & Purchases** (CRUD, Receive, Cancel) | Yes | Yes | No |
| **Customers** (View, Create) | Yes | Yes | Yes |
| **Customers** (Edit / Deactivate) | Yes | Yes | No |
| **Sales** (Create sale, View invoices, Print/PDF, Record payment) | Yes | Yes | Yes |
| **Sales** (Cancel sale, Process Returns/Refunds) | Yes | Yes | No |
| **Dashboard** (Operational KPIs & Recent Sales) | Yes | Yes | Yes |
| **Dashboard & Reports** (Gross Profit, COGS, Financial Reports) | Yes | Yes | No |
| **Notifications** (View own/role alerts) | Yes | Yes | Yes |
