# LibriVault

A responsive online bookstore built with **Python (FastAPI)**, **MySQL**, **SQLAlchemy**, and a vanilla JavaScript/CSS frontend.

LibriVault retrieves real bibliographic records and book cover references from [Open Library](https://openlibrary.org/). It combines a searchable book catalogue with customer accounts, shopping carts, order management, inventory controls, and Razorpay payment integration.

---

## Features

- **Responsive storefront:** Warm editorial design, mobile navigation, interactive book cards, hover effects, and quick-view modals.
- **Animated shopping experience:** Book-to-cart animations and interactive cart updates.
- **Catalogue discovery:** Live search, genre filtering, pagination, and publication-year sorting.
- **Real book metadata:** Open Library work records, author information, and cover images.
- **Catalogue caching:** Book records are cached in MySQL so previously retrieved records remain available when Open Library is temporarily unavailable.
- **Customer accounts:** Registration, sign-in, password hashing, signed HTTP-only session cookies, and CSRF token validation.
- **Shopping cart:** Persistent account-scoped carts, quantity updates, and stock validation.
- **Order management:** Order history and delivery-address collection.
- **Online payments:** Razorpay Standard Checkout, server-side order creation, HMAC signature verification, captured-payment confirmation, and webhook handling.
- **Cash on Delivery:** Optional COD checkout, enabled by default. Disable it with `ENABLE_COD=false`.
- **Admin catalogue management:** Update book selling prices and inventory quantities.
- **Database persistence:** MySQL 8.4 integration with Docker Compose support.

---

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | MySQL 8.4 |
| ORM | SQLAlchemy |
| Frontend | HTML, CSS, JavaScript |
| Book metadata | Open Library API |
| Payments | Razorpay |
| Authentication | Password hashing, signed HTTP-only cookies |
| Containerization | Docker, Docker Compose |
| Testing | Pytest |

---

## Important Before Selling Books

Open Library provides bibliographic metadata and cover images. It does **not** provide retail prices, inventory, shipping, or physical book fulfilment.

LibriVault uses the following merchant-defined initial values for newly discovered books:

- `DEFAULT_BOOK_PRICE_INR`
- `DEFAULT_BOOK_STOCK`

These are initial application values, not verified publisher prices or marketplace inventory.

Before accepting live orders, the store owner must sign in with the configured admin account and set actual selling prices and real stock quantities.

This project creates and tracks orders, but it does not independently connect to a wholesaler, publisher, warehouse, courier, GST invoicing service, refund desk, or inventory supplier. Those operational services must be arranged separately before publicly selling physical books.

---

## Getting Started

### Option 1: Run Locally with Docker (Recommended)

**Prerequisites**

- Docker Desktop
- Docker Compose

**Step 1. Clone the repository**

```bash
git clone https://github.com/abhinavbijagare/LibriVault.git
cd LibriVault
```

**Step 2. Create your environment file**

Copy `.env.example` to `.env`.

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

On macOS/Linux:

```bash
cp .env.example .env
```

**Step 3. Configure environment variables**

Open `.env` and replace the example values.

Set:

- `SECRET_KEY` to a strong random secret.
- `ADMIN_EMAIL` to your administrator email.
- `ADMIN_PASSWORD` to a strong, unique password.
- `MYSQL_PASSWORD` to a strong database password.
- `MYSQL_ROOT_PASSWORD` to a different strong database root password.

Ensure the application database password matches the `MYSQL_PASSWORD` configuration.

**Step 4. Build and start the application**

```bash
docker compose up --build
```

**Step 5. Open LibriVault**

Visit:

[http://localhost:8000](http://localhost:8000)

MySQL data is persisted in the `librivault_mysql` Docker volume. The application creates its database tables on first startup.

To stop the application:

```bash
docker compose down
```

To stop the application and remove its containers without deleting the persisted database volume:

```bash
docker compose down
```

---

## Populate the Trending Catalogue

LibriVault includes an importer for approximately 450 trending Open Library works, including author information and cover IDs.

Run this command from the project root after configuring `.env` and starting MySQL:

```powershell
.\.venv\Scripts\python.exe -m scripts.import_trending_catalog
```

The importer:

- Combines daily, weekly, and monthly Open Library trend feeds.
- Imports real bibliographic records.
- Includes author information and cover IDs.
- Is safe to rerun.
- Preserves existing store prices and stock.
- Updates the default catalogue with imported books.
- Generates short descriptions using each book's subject metadata.

Book covers are served through Open Library's Covers service and therefore require access to that service.

---

## Environment Variables

Create a `.env` file in the project root. This file must never be committed to GitHub.

Example configuration:

```dotenv
# Application security
SECRET_KEY=use-a-long-random-secret
SESSION_HTTPS_ONLY=false

# Administrator account
ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=use-a-long-unique-password
ADMIN_NAME=LibriVault Admin

# MySQL configuration
MYSQL_PASSWORD=your-strong-mysql-password
MYSQL_ROOT_PASSWORD=your-different-strong-root-password

# Database connection for direct local execution
DATABASE_URL=mysql+pymysql://librivault:your-strong-mysql-password@127.0.0.1:3306/librivault?charset=utf8mb4
```

**Important:**

- Replace every example value with your own configuration.
- Do not use the example passwords in production.
- Docker Compose overrides `DATABASE_URL` inside the web container to use the internal `db` hostname and the configured `MYSQL_PASSWORD`.
- Keep actual credentials out of source control.

---

## Option 2: Run Without Docker

### Prerequisites

- Python 3.11 or later
- MySQL 8.x
- Git
- PowerShell on Windows (for the included helper scripts)

### Windows Setup

The repository includes PowerShell setup and startup scripts.

**Step 1. Install dependencies**

```powershell
.\scripts\setup_windows.ps1
```

**Step 2. Configure the application**

Create your `.env` file from `.env.example` and configure your database credentials and application secrets.

Start your MySQL service before launching the application.

**Step 3. Start LibriVault**

```powershell
.\scripts\run_windows.ps1
```

### Manual Setup

**Step 1. Create a virtual environment**

Windows:

```powershell
python -m venv .venv
```

Activate it:

```powershell
.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Step 2. Install dependencies**

```bash
pip install -r requirements.txt
```

**Step 3. Create the MySQL database**

Log in to MySQL and execute:

```sql
CREATE DATABASE librivault
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

CREATE USER 'librivault'@'localhost'
IDENTIFIED BY 'your-strong-password';

GRANT ALL PRIVILEGES ON librivault.*
TO 'librivault'@'localhost';

FLUSH PRIVILEGES;
```

Replace `your-strong-password` with your actual database password.

**Step 4. Configure `.env`**

```dotenv
DATABASE_URL=mysql+pymysql://librivault:your-strong-password@127.0.0.1:3306/librivault?charset=utf8mb4

SECRET_KEY=your-long-random-secret

ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=your-strong-admin-password
ADMIN_NAME=LibriVault Admin

SESSION_HTTPS_ONLY=false
```

Use the same password in the MySQL user configuration and the database connection URL. URL-encode special characters in database passwords when necessary.

**Step 5. Start the application**

```bash
uvicorn app.main:app --reload
```

Open:

[http://localhost:8000](http://localhost:8000)

---

## Enable Online Payments with Razorpay

LibriVault supports Razorpay Standard Checkout for online payments.

### Configuration

1. Create or activate a Razorpay merchant account.
2. Start with Razorpay **Test Mode** API credentials.
3. Add the following variables to your `.env` file:

```dotenv
RAZORPAY_KEY_ID=your-razorpay-key-id
RAZORPAY_KEY_SECRET=your-razorpay-key-secret
RAZORPAY_WEBHOOK_SECRET=your-razorpay-webhook-secret
```

4. Restart the application.
5. The online payment option will appear at checkout when payment configuration is available.
6. Register the following webhook URL in your Razorpay dashboard:

```text
https://YOUR_DOMAIN/api/webhooks/razorpay
```

7. Configure the matching webhook secret.
8. Test successful, failed, cancelled, and interrupted payment scenarios.
9. Confirm that orders are marked as paid only after backend verification.
10. Complete merchant activation and replace test credentials with Live Mode credentials before accepting real payments.

### Payment Security

The application implements:

- Server-side Razorpay order creation.
- HMAC checkout signature verification.
- Server-side payment capture confirmation.
- Razorpay webhook verification.
- Idempotent webhook handling for already-finalised orders.

**Never expose Razorpay secrets in frontend JavaScript, HTML, or public repositories.**

The Razorpay key secret and webhook secret must remain server-side. The application verifies checkout signatures and checks with Razorpay that a payment has been captured before marking an order as paid.

---

## Deployment

For public deployment, use a Docker-compatible hosting provider and a managed MySQL 8.x database.

Configure the following environment variables through your hosting provider's secret manager:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Managed MySQL connection string |
| `SECRET_KEY` | Strong, unique application secret |
| `ENVIRONMENT` | Set to `production` |
| `SESSION_HTTPS_ONLY` | Set to `true` when served over HTTPS |
| `ADMIN_EMAIL` | Initial administrator email |
| `ADMIN_PASSWORD` | Strong administrator password |
| `RAZORPAY_KEY_ID` | Razorpay merchant key ID |
| `RAZORPAY_KEY_SECRET` | Razorpay server-side key secret |
| `RAZORPAY_WEBHOOK_SECRET` | Razorpay webhook verification secret |

Additional deployment requirements:

- Configure MySQL connection strings with `charset=utf8mb4`.
- Use a fresh, strong production `SECRET_KEY`.
- Enable HTTPS.
- Restrict database network access.
- Use a managed database with automated backups.
- Keep all application secrets in the hosting provider's secret manager.
- Configure Razorpay Live Mode only after merchant activation and end-to-end testing.
- Configure a real support contact, shipping policy, return/refund policy, privacy policy, and terms of service before public launch.

The Docker container listens on port `8000`. The included `Procfile` supports hosting platforms that provide a `PORT` environment variable.

Terminate TLS at your hosting provider or reverse proxy.

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Application and database health |
| GET | `/api/books` | Catalogue search and filtering |
| GET | `/api/auth/me` | Current authenticated account |
| GET | `/api/cart` | Retrieve the customer's cart |
| GET | `/api/orders` | Retrieve order history |
| GET | `/api/admin/catalog` | Admin catalogue management |
| POST | `/api/checkout/razorpay` | Create a Razorpay checkout order |
| POST | `/api/checkout/razorpay/verify` | Verify an online payment |
| POST | `/api/checkout/cod` | Place a Cash on Delivery order |
| POST | `/api/webhooks/razorpay` | Receive Razorpay payment webhooks |

---

## Catalogue Source and Attribution

LibriVault uses [Open Library](https://openlibrary.org/) for book search and bibliographic metadata.

The following Open Library services are used:

- [Open Library API Documentation](https://openlibrary.org/developers/api)
- [Open Library Covers API](https://openlibrary.org/dev/docs/api/covers)

Search requests are made when users browse the catalogue. The application keeps requests paginated instead of bulk-downloading the entire catalogue.

Previously retrieved records are cached locally in MySQL.

Open Library's API is experimental and may change. Follow its current usage guidelines and register application/contact details before public deployment.

---

## Security Checklist

Before deploying LibriVault publicly:

- [ ] Replace all example passwords and secrets.
- [ ] Keep `.env` private and excluded from Git.
- [ ] Never commit API keys, database passwords, or private credentials.
- [ ] Use HTTPS in production.
- [ ] Set `SESSION_HTTPS_ONLY=true` in production.
- [ ] Use a strong, unique `SECRET_KEY`.
- [ ] Restrict MySQL access to the application database.
- [ ] Review administrator access and permissions.
- [ ] Test Razorpay payments using Test Mode before enabling Live Mode.
- [ ] Verify payment signatures and webhook requests.
- [ ] Configure shipping, refunds, and customer support.
- [ ] Review applicable local legal and tax requirements before accepting real orders.

---

## Project Status

LibriVault is a full-stack bookstore and library-management application built with a Python backend, MySQL database, and JavaScript/CSS frontend.

The project includes customer authentication, catalogue browsing, shopping cart functionality, inventory management, order tracking, and payment integration.

**Repository:** [github.com/abhinavbijagare/LibriVault](https://github.com/abhinavbijagare/LibriVault)

