import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    successful = "successful"
    failed = "failed"
    expired = "expired"
    cancelled = "cancelled"
    refunded = "refunded"


class MessageStatus(str, enum.Enum):
    processed = "processed"
    failed = "failed"
    crisis_routed = "crisis_routed"
    safety_check = "safety_check"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    locale: Mapped[str] = mapped_column(String(8), default="en")
    privacy_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_disclosure_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    analytics_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    entitlements: Mapped[list["Entitlement"]] = relationship(back_populates="user")
    sessions: Mapped[list["CoachingSession"]] = relationship(back_populates="user")


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"

    key: Mapped[str] = mapped_column(String(400), primary_key=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MagicLinkToken(Base):
    __tablename__ = "magic_link_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentOrder(Base):
    __tablename__ = "payment_orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    external_order_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    amount_satang: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="THB")
    source_type: Mapped[str] = mapped_column(String(32), default="promptpay")
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="paymentstatus", create_constraint=False), default=PaymentStatus.pending
    )
    omise_charge_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    promptpay_qr_uri: Mapped[str | None] = mapped_column(Text)
    is_test: Mapped[bool] = mapped_column(Boolean, default=True)
    mode_slug: Mapped[str] = mapped_column(String(64))
    utm_channel: Mapped[str | None] = mapped_column(String(64))
    utm_payload: Mapped[dict | None] = mapped_column(JSONB)
    provider: Mapped[str] = mapped_column(String(32), default="omise")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship()
    entitlement: Mapped["Entitlement | None"] = relationship(back_populates="payment_order")


class Entitlement(Base):
    __tablename__ = "entitlements"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    payment_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_orders.id"), unique=True)
    messages_total: Mapped[int] = mapped_column(Integer)
    messages_remaining: Mapped[int] = mapped_column(Integer)
    mode_slug: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="entitlements")
    payment_order: Mapped[PaymentOrder] = relationship(back_populates="entitlement")
    sessions: Mapped[list["CoachingSession"]] = relationship(back_populates="entitlement")


class CoachingSession(Base):
    __tablename__ = "coaching_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    entitlement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entitlements.id"), index=True)
    mode_slug: Mapped[str] = mapped_column(String(64))
    locale: Mapped[str] = mapped_column(String(8), default="en")
    finished_early: Mapped[bool] = mapped_column(Boolean, default=False)
    summary_json: Mapped[dict | None] = mapped_column(JSONB)
    satisfaction_rating: Mapped[int | None] = mapped_column(Integer)
    reported_benefit: Mapped[str | None] = mapped_column(Text)
    session_spend_usd: Mapped[float] = mapped_column(Float, default=0.0)
    session_memory_json: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="sessions")
    entitlement: Mapped[Entitlement] = relationship(back_populates="sessions")
    messages: Mapped[list["CoachingMessage"]] = relationship(back_populates="session")
    usage_logs: Mapped[list["AIUsageLog"]] = relationship(back_populates="session")


class CoachingMessage(Base):
    __tablename__ = "coaching_messages"
    __table_args__ = (UniqueConstraint("session_id", "idempotency_key", name="uq_session_idempotency"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coaching_sessions.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))
    user_text: Mapped[str | None] = mapped_column(Text)
    assistant_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[MessageStatus] = mapped_column(
        Enum(MessageStatus, name="messagestatus", create_constraint=False)
    )
    credit_deducted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped[CoachingSession] = relationship(back_populates="messages")


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coaching_sessions.id"), index=True)
    call_type: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped[CoachingSession] = relationship(back_populates="usage_logs")


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(32))
    event_id: Mapped[str] = mapped_column(String(128), unique=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SpendReservationStatus(str, enum.Enum):
    pending = "pending"
    committed = "committed"
    released = "released"
    expired = "expired"
    uncertain = "uncertain"


class SpendReservation(Base):
    __tablename__ = "spend_reservations"
    __table_args__ = (UniqueConstraint("request_id", name="uq_spend_res_request_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coaching_sessions.id"), index=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reserved_usd: Mapped[float] = mapped_column(Float)
    status: Mapped[SpendReservationStatus] = mapped_column(
        Enum(SpendReservationStatus, name="spendreservationstatus", create_constraint=False),
        default=SpendReservationStatus.pending,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SpendBudget(Base):
    """Singleton-style row for cumulative experiment cap tracking."""

    __tablename__ = "spend_budgets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    cumulative_spend_usd: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    event_name: Mapped[str] = mapped_column(String(64), index=True)
    properties: Mapped[dict | None] = mapped_column(JSONB)
    utm_channel: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())