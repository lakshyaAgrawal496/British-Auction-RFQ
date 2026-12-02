from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_session
from ..models import AuctionStatus
from ..realtime.manager import ALL
from ..schemas import QuoteCreate, RFQCreate, RFQDetailOut, RFQSummaryOut, SubmitQuoteOut
from ..services import AuctionService
from ..services.presenter import build_detail, build_summary, quote_out, ranked_quotes
from .deps import get_service

router = APIRouter(prefix="/api/v1")


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.post("/rfqs", response_model=RFQDetailOut, status_code=201)
async def create_rfq(body: RFQCreate, session: AsyncSession = Depends(get_session), svc: AuctionService = Depends(get_service)):
    rfq = await svc.create_rfq(session, body)
    return build_detail(rfq, svc.clock())


@router.get("/rfqs", response_model=list[RFQSummaryOut])
async def list_rfqs(
    status: AuctionStatus | None = Query(None),
    session: AsyncSession = Depends(get_session),
    svc: AuctionService = Depends(get_service),
):
    now = svc.clock()
    return [build_summary(r, now) for r in await svc.list_rfqs(session, status)]


@router.get("/rfqs/{rfq_id}", response_model=RFQDetailOut)
async def get_rfq(rfq_id: str, session: AsyncSession = Depends(get_session), svc: AuctionService = Depends(get_service)):
    return build_detail(await svc.get_rfq(session, rfq_id), svc.clock())


@router.post("/rfqs/{rfq_id}/quotes", response_model=SubmitQuoteOut, status_code=201)
async def submit_quote(
    rfq_id: str, body: QuoteCreate, session: AsyncSession = Depends(get_session), svc: AuctionService = Depends(get_service)
):
    res = await svc.submit_quote(session, rfq_id, body)
    ranked = {q.id: q for q in ranked_quotes(res.rfq)}
    return SubmitQuoteOut(
        quote=ranked.get(res.quote.id) or quote_out(res.quote),
        extended=res.decision.extended,
        extension_blocked=res.decision.blocked_by_cap and not res.decision.extended,
        message=res.message,
        rfq=build_detail(res.rfq, svc.clock()),
    )


def build_ws_router(manager) -> APIRouter:
    ws_router = APIRouter()

    async def _serve(room: str, ws: WebSocket):
        await manager.connect(room, ws)
        try:
            while True:
                msg = await ws.receive_text()  # keep-alive pings from clients
                if msg == "ping":
                    await ws.send_text("pong")
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect(room, ws)

    @ws_router.websocket("/ws/rfqs")
    async def ws_all(ws: WebSocket):
        await _serve(ALL, ws)

    @ws_router.websocket("/ws/rfqs/{rfq_id}")
    async def ws_one(ws: WebSocket, rfq_id: str):
        await _serve(rfq_id, ws)

    return ws_router
