from pydantic import BaseModel, Field, field_validator


class RegisterPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=190)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address.")
        return value


class LoginPayload(BaseModel):
    email: str
    password: str


class CartAddPayload(BaseModel):
    book_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class CartUpdatePayload(BaseModel):
    quantity: int = Field(ge=1, le=20)


class ShippingPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=190)
    phone: str = Field(min_length=8, max_length=20)

    @field_validator("email")
    @classmethod
    def validate_shipping_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address.")
        return value
    address: str = Field(min_length=8, max_length=500)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    postal_code: str = Field(min_length=4, max_length=12)


class CheckoutPayload(BaseModel):
    shipping: ShippingPayload


class VerifyPaymentPayload(BaseModel):
    order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class AdminBookUpdatePayload(BaseModel):
    price_inr: int = Field(ge=1, le=1000000)
    stock: int = Field(ge=0, le=100000)
