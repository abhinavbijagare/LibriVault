from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.models import Book, CartItem, Order, OrderItem, User
from app.schemas import (
    AdminBookUpdatePayload,
    CartAddPayload,
    CartUpdatePayload,
    CheckoutPayload,
    LoginPayload,
    RegisterPayload,
    VerifyPaymentPayload,
)
from app.security import csrf_token, get_current_user, hash_password, require_csrf, verify_password
from app.services.openlibrary import search_openlibrary, short_description
from app.services.payments import (
    create_razorpay_order,
    new_public_order_id,
    verify_checkout_signature,
    verify_webhook_signature,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("librivault")
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment.lower() == "production":
        if settings.secret_key == "change-this-secret-before-deploying" or len(settings.secret_key) < 32:
            raise RuntimeError("Set a unique SECRET_KEY of at least 32 characters before production deployment.")
        if not settings.session_https_only:
            logger.warning("SESSION_HTTPS_ONLY should be true when the production site is served over HTTPS.")
    Base.metadata.create_all(bind=engine)
    book_columns = {column["name"] for column in inspect(engine).get_columns("books")}
    with engine.begin() as connection:
        if "description" not in book_columns:
            connection.execute(text("ALTER TABLE books ADD COLUMN description TEXT"))
        if "trend_rank" not in book_columns:
            connection.execute(text("ALTER TABLE books ADD COLUMN trend_rank INTEGER"))
    if settings.admin_email and settings.admin_password:
        with SessionLocal() as db:
            admin_email = settings.admin_email.strip().lower()
            admin = db.query(User).filter(User.email == admin_email).one_or_none()
            if admin is None:
                admin = User(
                    full_name=settings.admin_name,
                    email=admin_email,
                    password_hash=hash_password(settings.admin_password),
                    is_admin=True,
                )
                db.add(admin)
                db.commit()
                logger.info("Created the configured LibriVault admin account.")
            elif not admin.is_admin:
                admin.is_admin = True
                db.commit()
    yield


app = FastAPI(title="LibriVault API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="librivault_session",
    max_age=60 * 60 * 24 * 14,
    same_site="lax",
    https_only=settings.session_https_only,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def money(paise: int) -> dict:
    return {"paise": int(paise), "inr": round(int(paise) / 100, 2)}


def book_out(book: Book) -> dict:
    cover_url = f"https://covers.openlibrary.org/b/id/{book.cover_id}-L.jpg" if book.cover_id else None
    return {
        "id": book.id,
        "openlibrary_key": book.openlibrary_key,
        "title": book.title,
        "authors": book.authors or [],
        "description": book.description or short_description(
            book.subjects or [],
            book.title,
            book.authors or [],
            book.first_publish_year,
        ),
        "first_publish_year": book.first_publish_year,
        "cover_id": book.cover_id,
        "cover_url": cover_url,
        "subjects": (book.subjects or [])[:8],
        "isbn": (book.isbn or [])[:3],
        "publishers": (book.publishers or [])[:2],
        "price": money(book.price_paise),
        "stock": book.stock,
        "source_url": f"https://openlibrary.org/works/{book.openlibrary_key}",
    }


def user_out(user: User) -> dict:
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "is_admin": user.is_admin}


def get_optional_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.get(User, int(user_id))


def require_user(request: Request, db: Session) -> User:
    return get_current_user(request, db)


def require_admin(request: Request, db: Session) -> User:
    user = require_user(request, db)
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user


def get_cart_items(db: Session, user_id: int) -> list[CartItem]:
    return (
        db.query(CartItem)
        .options(joinedload(CartItem.book))
        .filter(CartItem.user_id == user_id)
        .order_by(CartItem.created_at.desc())
        .all()
    )


def cart_out(db: Session, user_id: int) -> dict:
    items = get_cart_items(db, user_id)
    lines = []
    subtotal = 0
    count = 0
    for item in items:
        line_total = item.book.price_paise * item.quantity
        subtotal += line_total
        count += item.quantity
        lines.append({"id": item.id, "quantity": item.quantity, "line_total": money(line_total), "book": book_out(item.book)})
    return {"items": lines, "subtotal": money(subtotal), "item_count": count}


def create_order_items(db: Session, order: Order, cart_items: list[CartItem]) -> None:
    for item in cart_items:
        book = item.book
        if book.stock < item.quantity:
            raise HTTPException(status_code=409, detail=f"Only {book.stock} copies of ‘{book.title}’ are currently available.")
        order.items.append(
            OrderItem(
                book_id=book.id,
                title=book.title,
                authors=book.authors or [],
                cover_id=book.cover_id,
                unit_price_paise=book.price_paise,
                quantity=item.quantity,
            )
        )


def finalize_order(db: Session, order: Order, payment_id: str | None = None, status_value: str = "paid") -> None:
    # Lock the order row so a browser callback and a duplicate webhook cannot both
    # decrement inventory for the same captured payment.
    order = (
        db.query(Order)
        .filter(Order.id == order.id)
        .with_for_update()
        .populate_existing()
        .one()
    )
    if order.status in {"paid", "confirmed_cod"}:
        return
    for line in order.items:
        book = db.query(Book).filter(Book.id == line.book_id).with_for_update().one()
        if book.stock < line.quantity:
            raise HTTPException(status_code=409, detail="A book in this order is no longer in stock. Please contact LibriVault support before placing another order.")
        book.stock -= line.quantity
    order.status = status_value
    if payment_id:
        order.razorpay_payment_id = payment_id
    db.query(CartItem).filter(CartItem.user_id == order.user_id).delete(synchronize_session=False)
    db.commit()


def order_out(order: Order) -> dict:
    return {
        "id": order.public_id,
        "status": order.status,
        "payment_method": order.payment_method,
        "total": money(order.total_paise),
        "shipping": order.shipping_address,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "items": [
            {
                "title": item.title,
                "authors": item.authors or [],
                "quantity": item.quantity,
                "unit_price": money(item.unit_price_paise),
                "cover_url": f"https://covers.openlibrary.org/b/id/{item.cover_id}-M.jpg" if item.cover_id else None,
            }
            for item in order.items
        ],
    }


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.query(func.count(User.id)).scalar()
        return {"status": "ok", "database": "connected", "app": "LibriVault"}
    except Exception as exc:
        logger.exception("Database health check failed")
        raise HTTPException(status_code=503, detail="Database is unavailable.") from exc


@app.get("/api/csrf")
def get_csrf(request: Request):
    return {"csrf_token": csrf_token(request)}


@app.get("/api/config")
def public_config():
    return {
        "app_name": settings.app_name,
        "payments_enabled": bool(settings.razorpay_key_id and settings.razorpay_key_secret),
        "cod_enabled": settings.enable_cod,
    }


@app.get("/api/auth/me")
def auth_me(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if not user:
        return {"user": None}
    return {"user": user_out(user)}


@app.post("/api/auth/register")
def register(payload: RegisterPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(full_name=payload.full_name.strip(), email=email, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    db.refresh(user)
    request.session.clear()
    request.session["user_id"] = user.id
    csrf_token(request)
    return {"user": user_out(user), "message": "Welcome to LibriVault."}


@app.post("/api/auth/login")
def login(payload: LoginPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    request.session.clear()
    request.session["user_id"] = user.id
    csrf_token(request)
    return {"user": user_out(user), "message": f"Welcome back, {user.full_name.split()[0]}."}


@app.post("/api/auth/logout")
def logout(request: Request):
    require_csrf(request)
    request.session.clear()
    return {"message": "You have been signed out."}


@app.get("/api/books")
async def list_books(
    query: str = "",
    genre: str = "",
    sort: str = "relevance",
    page: int = 1,
    limit: int = 24,
    db: Session = Depends(get_db),
):
    page = max(1, min(page, 1000))
    limit = max(1, min(limit, 48))
    sort = sort if sort in {"relevance", "oldest", "newest"} else "relevance"
    if not query.strip() and not genre.strip() and sort == "relevance":
        trending_query = (
            db.query(Book)
            .filter(Book.trend_rank.is_not(None))
            .order_by(Book.trend_rank.asc())
        )
        total = trending_query.count()
        if total:
            books = trending_query.offset((page - 1) * limit).limit(limit).all()
            return {
                "books": [book_out(book) for book in books],
                "total": total,
                "page": page,
                "limit": limit,
                "source": "saved trending catalogue",
            }
    try:
        result = await search_openlibrary(db, query=query[:120], genre=genre[:40], sort=sort, page=page, limit=limit)
        return {"books": [book_out(book) for book in result["books"]], "total": result["total"], "page": page, "limit": limit, "source": "Open Library"}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Open Library lookup failed; serving cached catalogue: %s", exc)
        cached_query = db.query(Book)
        if query.strip():
            cached_query = cached_query.filter(Book.title.ilike(f"%{query.strip()[:80]}%"))
        if sort == "oldest":
            cached_query = cached_query.order_by(Book.first_publish_year.asc().nullslast())
        elif sort == "newest":
            cached_query = cached_query.order_by(Book.first_publish_year.desc().nullslast())
        else:
            cached_query = cached_query.order_by(Book.updated_at.desc())
        total = cached_query.count()
        books = cached_query.offset((page - 1) * limit).limit(limit).all()
        return {"books": [book_out(book) for book in books], "total": total, "page": page, "limit": limit, "source": "cached", "notice": "Showing saved catalogue results while the live catalogue reconnects."}


@app.get("/api/books/{book_id}")
def get_book(book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    return {"book": book_out(book)}


@app.get("/api/cart")
def get_cart(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if not user:
        return {"items": [], "subtotal": money(0), "item_count": 0}
    return cart_out(db, user.id)


@app.post("/api/cart/items")
def add_cart_item(payload: CartAddPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    book = db.get(Book, payload.book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found. Refresh the catalogue and try again.")
    if book.stock <= 0:
        raise HTTPException(status_code=409, detail="This title is currently out of stock.")
    existing = db.query(CartItem).filter(CartItem.user_id == user.id, CartItem.book_id == book.id).one_or_none()
    next_quantity = (existing.quantity if existing else 0) + payload.quantity
    if next_quantity > min(book.stock, 20):
        raise HTTPException(status_code=409, detail=f"Only {book.stock} copies are currently available.")
    if existing:
        existing.quantity = next_quantity
    else:
        db.add(CartItem(user_id=user.id, book_id=book.id, quantity=payload.quantity))
    db.commit()
    return cart_out(db, user.id)


@app.patch("/api/cart/items/{item_id}")
def update_cart_item(item_id: int, payload: CartUpdatePayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    item = db.query(CartItem).options(joinedload(CartItem.book)).filter(CartItem.id == item_id, CartItem.user_id == user.id).one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Cart item not found.")
    if payload.quantity > min(item.book.stock, 20):
        raise HTTPException(status_code=409, detail=f"Only {item.book.stock} copies are currently available.")
    item.quantity = payload.quantity
    db.commit()
    return cart_out(db, user.id)


@app.delete("/api/cart/items/{item_id}")
def delete_cart_item(item_id: int, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.user_id == user.id).one_or_none()
    if item:
        db.delete(item)
        db.commit()
    return cart_out(db, user.id)


@app.get("/api/orders")
def list_orders(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    orders = (
        db.query(Order)
        .options(joinedload(Order.items))
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(30)
        .all()
    )
    return {"orders": [order_out(order) for order in orders]}


@app.post("/api/checkout/razorpay")
async def checkout_razorpay(payload: CheckoutPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=503, detail="Online payments are not configured. Add Razorpay keys or choose Cash on Delivery.")
    cart_items = get_cart_items(db, user.id)
    if not cart_items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")
    total = sum(item.book.price_paise * item.quantity for item in cart_items)
    if total < 100:
        raise HTTPException(status_code=400, detail="The order total is below the payment provider minimum.")
    public_id = new_public_order_id()
    order = Order(
        public_id=public_id,
        user_id=user.id,
        total_paise=total,
        status="payment_pending",
        payment_method="razorpay",
        shipping_address=payload.shipping.model_dump(),
    )
    create_order_items(db, order, cart_items)
    db.add(order)
    db.flush()
    try:
        gateway_order = await create_razorpay_order(total, receipt=public_id.replace("-", "")[:40])
    except Exception:
        db.rollback()
        raise
    order.razorpay_order_id = gateway_order["id"]
    db.commit()
    return {
        "order_id": order.public_id,
        "gateway_order_id": order.razorpay_order_id,
        "amount": total,
        "currency": "INR",
        "key_id": settings.razorpay_key_id,
        "customer": {"name": payload.shipping.full_name, "email": payload.shipping.email, "contact": payload.shipping.phone},
        "brand": settings.app_name,
    }


@app.post("/api/checkout/razorpay/verify")
async def verify_razorpay(payload: VerifyPaymentPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    order = (
        db.query(Order)
        .options(joinedload(Order.items))
        .filter(Order.public_id == payload.order_id, Order.user_id == user.id)
        .one_or_none()
    )
    if not order or not order.razorpay_order_id:
        raise HTTPException(status_code=404, detail="Checkout order not found.")
    if not verify_checkout_signature(order.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature):
        raise HTTPException(status_code=400, detail="Payment verification failed. No order has been confirmed.")

    # Confirm the provider's server-side payment state before fulfilling the order.
    auth = (settings.razorpay_key_id, settings.razorpay_key_secret)
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(f"https://api.razorpay.com/v1/payments/{payload.razorpay_payment_id}", auth=auth)
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Payment status could not be confirmed. Please contact support before retrying.")
    payment = response.json()
    if (
        payment.get("order_id") != order.razorpay_order_id
        or payment.get("status") != "captured"
        or int(payment.get("amount", -1)) != order.total_paise
        or payment.get("currency") != "INR"
    ):
        raise HTTPException(status_code=409, detail="The payment amount or capture status could not be confirmed. Your order is not confirmed.")
    finalize_order(db, order, payment_id=payload.razorpay_payment_id, status_value="paid")
    return {"message": "Payment verified. Your LibriVault order is confirmed.", "order": order_out(order)}


@app.post("/api/checkout/cod")
def checkout_cod(payload: CheckoutPayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = require_user(request, db)
    if not settings.enable_cod:
        raise HTTPException(status_code=403, detail="Cash on Delivery is currently unavailable.")
    cart_items = get_cart_items(db, user.id)
    if not cart_items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")
    total = sum(item.book.price_paise * item.quantity for item in cart_items)
    order = Order(
        public_id=new_public_order_id(),
        user_id=user.id,
        total_paise=total,
        status="confirmed_cod",
        payment_method="cash_on_delivery",
        shipping_address=payload.shipping.model_dump(),
    )
    create_order_items(db, order, cart_items)
    db.add(order)
    db.flush()
    for item in order.items:
        book = db.query(Book).filter(Book.id == item.book_id).with_for_update().one()
        if book.stock < item.quantity:
            raise HTTPException(status_code=409, detail=f"Only {book.stock} copies of ‘{item.title}’ remain. Please update your bag.")
        book.stock -= item.quantity
    db.query(CartItem).filter(CartItem.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    db.refresh(order)
    return {"message": "Order placed. Pay when your books arrive.", "order": order_out(order)}


@app.post("/api/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    if not verify_webhook_signature(raw_body, signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")
    try:
        event = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")
    event_name = event.get("event")
    payment_entity = event.get("payload", {}).get("payment", {}).get("entity", {})
    gateway_order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id")
    if gateway_order_id:
        order = db.query(Order).options(joinedload(Order.items)).filter(Order.razorpay_order_id == gateway_order_id).one_or_none()
        if order and event_name == "payment.captured" and order.status == "payment_pending":
            try:
                if int(payment_entity.get("amount", -1)) != order.total_paise or payment_entity.get("currency") != "INR":
                    raise HTTPException(status_code=409, detail="Webhook payment does not match the expected order amount.")
                finalize_order(db, order, payment_id=payment_id, status_value="paid")
            except HTTPException:
                db.rollback()
                logger.exception("Captured payment could not be fulfilled for order %s", order.public_id)
        elif order and event_name == "payment.failed" and order.status == "payment_pending":
            order.status = "payment_failed"
            db.commit()
    return {"received": True}


@app.get("/api/admin/catalog")
def admin_catalog(request: Request, query: str = "", db: Session = Depends(get_db)):
    require_admin(request, db)
    q = db.query(Book)
    if query.strip():
        q = q.filter(Book.title.ilike(f"%{query.strip()[:80]}%"))
    books = q.order_by(Book.updated_at.desc()).limit(100).all()
    return {"books": [book_out(book) for book in books]}


@app.patch("/api/admin/catalog/{book_id}")
def admin_update_book(book_id: int, payload: AdminBookUpdatePayload, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    require_admin(request, db)
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    book.price_paise = payload.price_inr * 100
    book.stock = payload.stock
    db.commit()
    db.refresh(book)
    return {"book": book_out(book), "message": "Store price and stock updated."}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled server error on %s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong. Please try again."})
