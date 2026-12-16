# LibriVault

A responsive online bookstore built with **Python (FastAPI)**, **MySQL**, SQLAlchemy, and a vanilla JavaScript/CSS frontend. The catalogue is populated on demand from Open Library, including real bibliographic records and cover-image IDs.

## What's included

- Responsive storefront with a warm editorial visual style, mobile navigation, book hover states, quick-view modals, and animated book-to-cart flight.
- Live catalogue search, genre filters, pagination, and publication-year sorting (newest first / oldest first).
- Open Library work metadata and cover images. Results are cached in MySQL so previously viewed catalogue records can still be shown if the upstream service is temporarily unavailable.
- Customer registration, sign-in, signed HTTP-only session cookies, password hashing, CSRF token checks, and account-scoped carts.
- Persistent cart with quantity updates, stock checks, order history, and delivery-address capture.
- Razorpay Standard Checkout integration with server-side order creation, HMAC signature verification, server-side captured-payment confirmation, and a webhook endpoint.
- Optional Cash on Delivery flow, enabled by default. Disable with `ENABLE_COD=false` if the store does not offer it.
- Admin catalogue screen for changing store prices and inventory quantities.
- Docker Compose setup for the app and MySQL 8.4.

## Important before selling books

Open Library provides bibliographic metadata and cover images; it does **not** provide retail prices, stock levels, shipping, or book fulfilment. LibriVault therefore treats `DEFAULT_BOOK_PRICE_INR` and `DEFAULT_BOOK_STOCK` as **merchant-defined initial values** for newly discovered records. They are not represented as publisher prices or verified marketplace inventory. Sign in with the configured admin account and set your actual selling prices and real stock before taking live orders.

This project creates and tracks orders, but it does not connect to a wholesaler, publisher, warehouse, courier, GST invoicing service, refund desk, or inventory supplier. Those operational services need to be arranged by the store owner before publicly selling physical books.

## Run locally with Docker (recommended)

1. Install Docker Desktop.
2. Copy `.env.example` to `.env`.
3. Replace `SECRET_KEY`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD`. Set a strong `MYSQL_ROOT_PASSWORD` and `MYSQL_PASSWORD` in `.env` or your shell environment. Make the app's database password match `MYSQL_PASSWORD` by using the included Compose configuration.
4. Run:

   ```bash
   docker compose up --build
   ```

5. Open [http://localhost:8000](http://localhost:8000).

MySQL data is persisted in the `librivault_mysql` Docker volume. The app creates its tables on first startup.

### Populate the trending catalogue

To load 450 currently trending Open Library works (each with an author and cover ID) into the database, run from the project root after configuring `.env` and starting MySQL:

```powershell
.\.venv\Scripts\python.exe -m scripts.import_trending_catalog
```

The importer combines daily, weekly, and monthly trend feeds, is safe to rerun, preserves existing store prices and stock, and updates the default catalogue with the imported books. Short descriptions are generated from each work's subject metadata. Covers are served by Open Library and therefore require access to its Covers service.

### Environment variables for Docker Compose

Add these to `.env` (the `.env` file is not committed):

```dotenv
SECRET_KEY=use-a-long-random-secret
SESSION_HTTPS_ONLY=false
ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=use-a-long-unique-password
ADMIN_NAME=LibriVault Admin
MYSQL_PASSWORD=use-a-strong-mysql-password
MYSQL_ROOT_PASSWORD=use-a-different-strong-root-password
DATABASE_URL=mysql+pymysql://librivault:librivault@127.0.0.1:3306/librivault?charset=utf8mb4
```

Compose overrides `DATABASE_URL` inside the web container to use the internal `db` hostname and `MYSQL_PASSWORD` value.

## Run without Docker

Requirements: Python 3.11+ and a running MySQL 8.x instance. On Windows, the included PowerShell helpers install Python dependencies and start the app:

```powershell
.\scripts\setup_windows.ps1
# Edit .env and start your MySQL service, then:
.\scripts\run_windows.ps1
```

Requirements for a direct setup: Python 3.11+ and a running MySQL 8.x instance.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

Create a MySQL database and application user, then configure `.env`:

```sql
CREATE DATABASE librivault CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'librivault'@'localhost' IDENTIFIED BY 'your-strong-password';
GRANT ALL PRIVILEGES ON librivault.* TO 'librivault'@'localhost';
FLUSH PRIVILEGES;
```

```dotenv
DATABASE_URL=mysql+pymysql://librivault:your-strong-password@127.0.0.1:3306/librivault?charset=utf8mb4
SECRET_KEY=your-long-random-secret
ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=your-strong-admin-password
SESSION_HTTPS_ONLY=false
```

Start the app:

```bash
uvicorn app.main:app --reload
```

## Enable online payments (Razorpay)

1. Create/activate a Razorpay merchant account.
2. Start with **Test Mode** API credentials and set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in `.env`.
3. Restart the app. The online payment option will appear at checkout.
4. Register the webhook URL `https://YOUR_DOMAIN/api/webhooks/razorpay` in Razorpay and set the matching webhook secret as `RAZORPAY_WEBHOOK_SECRET`.
5. Test successful, failed, cancelled, and interrupted payments. Confirm that orders only become paid after backend verification.
6. Complete merchant activation, configure capture/payment methods, and replace test credentials with Live Mode credentials before accepting real payments.

The Razorpay secret and webhook secret must remain server-side. Never put them in frontend code or commit them to Git. The app checks the checkout signature and then asks Razorpay's API to confirm the payment is captured before it marks the order paid. The webhook endpoint is idempotent for already-finalised orders.

## Deploy

Deploy the app as a Docker web service and use a managed MySQL 8.x database. Set the production environment variables in the hosting provider's secret manager, not in source control. Configure:

- `DATABASE_URL` to the provider's MySQL connection string (with `charset=utf8mb4`).
- `SECRET_KEY` to a fresh, long random value.
- `ENVIRONMENT=production`.
- `SESSION_HTTPS_ONLY=true` when served over HTTPS.
- `ADMIN_EMAIL` and `ADMIN_PASSWORD` for the first admin account.
- Razorpay live credentials and webhook secret only after the merchant account is activated and end-to-end tests pass.

The container listens on port `8000`; the included `Procfile` supports hosts that provide a `PORT` variable. Terminate TLS at the hosting provider or reverse proxy. Use a managed database with automated backups, restrict database network access, and set a real support contact, shipping policy, return/refund policy, privacy policy, and terms before public launch.

## Useful endpoints

- `GET /api/health` — app/database health.
- `GET /api/books` — catalogue search and filtering.
- `GET /api/auth/me` — current account.
- `GET /api/cart` and `/api/orders` — authenticated account data.
- `GET /api/admin/catalog` — admin catalogue manager.
- `POST /api/checkout/razorpay` / `POST /api/checkout/razorpay/verify` — online checkout.
- `POST /api/checkout/cod` — Cash on Delivery checkout.
- `POST /api/webhooks/razorpay` — payment webhook receiver.

## Catalogue source and attribution

Book search and bibliographic fields come from [Open Library](https://openlibrary.org/developers/api); cover images are requested from the [Open Library Covers service](https://openlibrary.org/dev/docs/api/covers). Search requests are made when the user browses and are kept paginated rather than bulk-downloading the catalogue. Open Library's API is experimental and may change; the code keeps a local cache of records already retrieved. Respect Open Library's current usage guidelines and register the application/contact details for a public deployment.

## Security checklist

- Replace all example passwords/secrets.
- Use HTTPS and set `SESSION_HTTPS_ONLY=true` in production.
- Keep `.env` private and out of Git.
- Restrict the MySQL user to the LibriVault database.
- Use Razorpay's live keys only after account activation and test-mode verification.
- Review admin access, shipping, refunds, customer support and applicable local legal/tax requirements before taking real orders.
#   L i b r i V a u l t  
 #   L i b r i V a u l t  
 #   L i b r i V a u l t  
 #   L i b r i V a u l t  
 