from functools import lru_cache

from ..config import get_settings
from .base import PaymentGateway


@lru_cache
def get_gateway() -> PaymentGateway:
    s = get_settings()
    if s.payment_gateway == "midtrans":
        from .midtrans import MidtransGateway

        return MidtransGateway(s)
    from .mock import MockGateway

    return MockGateway(s)
