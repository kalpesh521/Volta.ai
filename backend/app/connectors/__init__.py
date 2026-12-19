"""
Real inverter connectors.

Adapters (one per vendor) fetch samples, `normalizer.normalize` turns them into the canonical
`TelemetryRecord` payload, and the connector worker publishes them on the same RabbitMQ route the
simulator uses, so the ingest worker, Timescale, Redis, WebSocket and Suryaa need no vendor knowledge.
"""
