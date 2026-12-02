"""FastAPI app: ticket intake, human review queue, evaluation and health."""

import asyncio
import contextlib
import json
import logging
from contextlib import asynccontextmanager

import redis
from aiokafka import AIOKafkaProducer
from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.agent import TriageAgent
from app.llm import OpenAIChat
from app.config import settings
from app.evaluation import run_eval
from app.models import Ticket, TriageResult
from app.store import TriageStore
from app.worker import consume_forever

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.store = TriageStore(redis_client)
    app.state.agent = TriageAgent(OpenAIChat(settings.openai_api_key, settings.openai_model),
                                  settings.max_agent_steps)
    app.state.producer = AIOKafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
    )
    await app.state.producer.start()

    consumer_task = None
    if settings.start_consumer:
        consumer_task = asyncio.create_task(consume_forever(app.state.agent, app.state.store, settings))
    yield
    if consumer_task:
        consumer_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await consumer_task
    await app.state.producer.stop()
    redis_client.close()


app = FastAPI(title="Support Triage Agent", version="0.1.0", lifespan=lifespan)


class ReviewRequest(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=500)


@app.post("/tickets", status_code=status.HTTP_202_ACCEPTED)
async def submit_ticket(ticket: Ticket, request: Request) -> dict:
    """Queue a ticket on Kafka; the consumer triages it asynchronously."""
    await request.app.state.producer.send_and_wait(
        settings.kafka_topic, ticket.model_dump(mode="json"), key=ticket.ticket_id.encode("utf-8")
    )
    return {"queued": True, "ticket_id": ticket.ticket_id}


@app.post("/tickets/triage-now", response_model=TriageResult)
async def triage_now(ticket: Ticket, request: Request) -> TriageResult:
    """Triage synchronously without Kafka. Handy for demos and debugging."""
    result = await asyncio.to_thread(request.app.state.agent.run, ticket)
    await asyncio.to_thread(request.app.state.store.save, result)
    return result


@app.get("/triage/{ticket_id}", response_model=TriageResult)
def get_triage(ticket_id: str, request: Request) -> TriageResult:
    result = request.app.state.store.get(ticket_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No triage result for this ticket yet")
    return result


@app.get("/reviews/pending", response_model=list[TriageResult])
def pending_reviews(request: Request) -> list[TriageResult]:
    return request.app.state.store.pending()


@app.post("/reviews/{ticket_id}", response_model=TriageResult)
def review(ticket_id: str, body: ReviewRequest, request: Request) -> TriageResult:
    """Human-in-the-loop: a support agent approves or rejects the draft before it is sent."""
    result = request.app.state.store.review(ticket_id, body.approved, body.note)
    if result is None:
        raise HTTPException(status_code=404, detail="Unknown ticket")
    return result


@app.post("/eval")
async def evaluate(request: Request) -> dict:
    return await asyncio.to_thread(run_eval, request.app.state.agent)


@app.get("/health")
def health(request: Request) -> dict:
    try:
        redis_ok = bool(request.app.state.store.r.ping())
    except redis.RedisError:
        redis_ok = False
    return {"status": "ok" if redis_ok else "degraded", "redis": redis_ok}
