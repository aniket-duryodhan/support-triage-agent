"""Kafka consumer: reads tickets from the topic and triages each one exactly once."""

import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer
from pydantic import ValidationError

from app.agent import TriageAgent
from app.config import Settings
from app.models import Ticket
from app.store import TriageStore

log = logging.getLogger(__name__)


async def consume_forever(agent: TriageAgent, store: TriageStore, settings: Settings) -> None:
    consumer = AIOKafkaConsumer(
        settings.kafka_topic,
        bootstrap_servers=settings.kafka_bootstrap,
        group_id=settings.kafka_group,
        enable_auto_commit=False,          # commit only after the ticket is handled
        auto_offset_reset="earliest",
        value_deserializer=lambda b: json.loads(b.decode("utf-8")),
    )
    await consumer.start()
    log.info("Consuming %s as group %s", settings.kafka_topic, settings.kafka_group)
    try:
        async for msg in consumer:
            await handle(msg.value, agent, store)
            await consumer.commit()
    finally:
        await consumer.stop()


async def handle(payload: dict, agent: TriageAgent, store: TriageStore) -> None:
    try:
        ticket = Ticket.model_validate(payload)
    except ValidationError as exc:
        log.error("Skipping malformed ticket: %s", exc.errors(include_url=False))
        return

    # Agent and Redis calls are blocking, so run them off the event loop.
    if not await asyncio.to_thread(store.claim, ticket.ticket_id):
        log.info("Ticket %s already processed; skipping duplicate delivery", ticket.ticket_id)
        return
    try:
        result = await asyncio.to_thread(agent.run, ticket)
        await asyncio.to_thread(store.save, result)
        log.info("Triaged %s as %s/%s in %d ms (human review: %s)", ticket.ticket_id,
                 result.decision.category.value, result.decision.priority.value,
                 result.latency_ms, result.decision.needs_human)
    except Exception:
        log.exception("Triage failed for %s; releasing claim for retry", ticket.ticket_id)
        await asyncio.to_thread(store.release, ticket.ticket_id)
