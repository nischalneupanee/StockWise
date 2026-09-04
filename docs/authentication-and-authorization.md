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
- Redis-backed sliding-window rate limiting on sensitive endpoints:
  - `POST /auth/login`: max 10 attempts / minute per IP + email.
  - `POST /auth/forgot-password`: max 5 requests / 15 minutes per IP.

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
