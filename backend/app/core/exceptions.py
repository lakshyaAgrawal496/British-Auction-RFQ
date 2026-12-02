class DomainError(Exception):
    """Base class for business-rule violations. Mapped to HTTP errors in the API layer."""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    status_code = 404


class ValidationRuleError(DomainError):
    status_code = 422


class AuctionNotOpenError(DomainError):
    """Bid rejected because the auction has not started, or is closed."""

    status_code = 409


class BidRuleError(DomainError):
    """Bid rejected by a bidding rule (e.g. not lower than the supplier's own last bid)."""

    status_code = 422
