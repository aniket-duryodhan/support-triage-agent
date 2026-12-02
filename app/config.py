"""Runtime settings, read from environment variables (see .env.example)."""

import os


class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
    kafka_topic: str = os.getenv("KAFKA_TOPIC", "support-tickets")
    kafka_group: str = os.getenv("KAFKA_GROUP", "triage-agent")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    max_agent_steps: int = int(os.getenv("MAX_AGENT_STEPS", "6"))
    start_consumer: bool = os.getenv("START_CONSUMER", "true").lower() == "true"


settings = Settings()
