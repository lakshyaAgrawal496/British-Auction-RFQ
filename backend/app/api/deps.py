from fastapi import Request

from ..services import AuctionService


def get_service(request: Request) -> AuctionService:
    return request.app.state.service
