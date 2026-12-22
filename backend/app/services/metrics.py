"""Thesis metrics, computed from timestamps the system already records.

Metric 1 - order processing time per paid order:
    t0 = payments.settled_at   (gateway confirms payment = order ready to process)
    t1 = notifications.sent_at (e-ticket delivered to the buyer)
    target: P95 < 5 s
Metric 2 - admin man-hours per production:
    sum of admin_time_entries.minutes per event, split by category
    (T_persiapan + ΣT_pesanan + T_pengecualian + T_rekap), plus the number of
    orders the system processed with no admin action, for comparison with the
    manual Google Forms + Excel baseline.
"""

import statistics
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AdminTimeEntry,
    AuditLog,
    Notification,
    NotificationStatus,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    Show,
)


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def processing_times(db: Session, event_id: uuid.UUID | None = None) -> dict:
    first_sent = (
        select(Notification.order_id, func.min(Notification.sent_at).label("sent_at"))
        .where(Notification.status == NotificationStatus.SENT).group_by(Notification.order_id).subquery()
    )
    settled = (
        select(Payment.order_id, func.min(Payment.settled_at).label("settled_at"))
        .where(Payment.status == PaymentStatus.SETTLED).group_by(Payment.order_id).subquery()
    )
    q = (
        select(Order.order_code, Order.created_at, settled.c.settled_at, first_sent.c.sent_at)
        .join(settled, settled.c.order_id == Order.id)
        .join(first_sent, first_sent.c.order_id == Order.id)
        .join(Show, Show.id == Order.show_id)
    )
    if event_id:
        q = q.where(Show.event_id == event_id)
    rows = db.execute(q.order_by(Order.created_at)).all()
    secs = [(r.sent_at - r.settled_at).total_seconds() for r in rows]
    return {
        "definition": "notifications.sent_at - payments.settled_at (seconds)",
        "count": len(secs),
        "mean": statistics.fmean(secs) if secs else None,
        "p50": _percentile(secs, 0.50),
        "p95": _percentile(secs, 0.95),
        "max": max(secs) if secs else None,
        "under_5s_pct": (100 * sum(x < 5 for x in secs) / len(secs)) if secs else None,
        "orders": [
            {"order_code": r.order_code, "settled_at": r.settled_at, "sent_at": r.sent_at,
             "seconds": (r.sent_at - r.settled_at).total_seconds()}
            for r in rows
        ],
    }


def admin_hours(db: Session, event_id: uuid.UUID) -> dict:
    rows = db.execute(
        select(AdminTimeEntry.category, func.sum(AdminTimeEntry.minutes))
        .where(AdminTimeEntry.event_id == event_id).group_by(AdminTimeEntry.category)
    ).all()
    by_cat = {c: int(m) for c, m in rows}
    total_min = sum(by_cat.values())
    show_ids = select(Show.id).where(Show.event_id == event_id)
    paid_orders = db.scalar(
        select(func.count()).select_from(Order)
        .where(Order.show_id.in_(show_ids), Order.status == OrderStatus.PAID)
    ) or 0
    admin_actions = db.scalar(
        # orders, not actions (cancel + resend on one order = 1); scanning tickets at the
        # door is not order handling, so it does not count
        select(func.count(func.distinct(AuditLog.order_id))).join(Order, Order.id == AuditLog.order_id)
        .where(Order.show_id.in_(show_ids), AuditLog.actor.notin_(["system", "buyer", "gateway"]),
               AuditLog.action != "TICKET_CHECKED_IN")
    ) or 0
    return {
        "definition": "sum of logged admin minutes per production",
        "minutes_by_category": by_cat,
        "total_minutes": total_min,
        "total_hours": round(total_min / 60, 2),
        "paid_orders": paid_orders,
        "orders_with_admin_action": admin_actions,
    }
