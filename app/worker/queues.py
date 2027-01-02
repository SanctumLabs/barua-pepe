"""
Queues and Exchanges
"""
import os

from kombu import Queue, Exchange

BARUA_DEFAULT_EXCHANGE_NAME = os.environ.get("BARUA_DEFAULT_EXCHANGE", "barua-exchange")
BARUA_DEFAULT_QUEUE_NAME = os.environ.get("BARUA_DEFAULT_QUEUE", "barua-default-queue")
BARUA_DEFAULT_ROUTING_KEY_NAME = os.environ.get(
    "BARUA_DEFAULT_ROUTING_KEY", "barua-default-routing-key"
)

BARUA_EXCHANGE_NAME = os.environ.get("BARUA_EXCHANGE", "barua-exchange")
BARUA_QUEUE_NAME = os.environ.get("BARUA_QUEUE", "barua-queue")
BARUA_ROUTING_KEY_NAME = os.environ.get("BARUA_ROUTING_KEY", "barua-routing-key")
barua_exchange = Exchange(name=BARUA_EXCHANGE_NAME, type="direct")

BARUA_ERROR_EXCHANGE_NAME = os.environ.get(
    "BARUA_ERROR_EXCHANGE", "barua-error-exchange"
)
BARUA_ERROR_QUEUE_NAME = os.environ.get("BARUA_ERROR_QUEUE", "barua-error-queue")
BARUA_ERROR_ROUTING_KEY_NAME = os.environ.get(
    "BARUA_ERROR_ROUTING_KEY", "barua-error-routing-key"
)
barua_error_exchange = Exchange(name=BARUA_ERROR_EXCHANGE_NAME, type="direct")

BARUA_ANALYTICS_QUEUE_NAME = os.environ.get(
    "BARUA_ANALYTICS_QUEUE", "barua-analytics-queue"
)
BARUA_ANALYTICS_ROUTING_KEY_NAME = os.environ.get(
    "BARUA_ANALYTICS_ROUTING_KEY", "barua-analytics-routing-key"
)
BARUA_ANALYTICS_EXCHANGE_NAME = os.environ.get(
    "BARUA_ANALYTICS_EXCHANGE", "barua-analytics-exchange"
)
barua_analytics_exchange = Exchange(name=BARUA_ANALYTICS_EXCHANGE_NAME, type="direct")

# The queues carry no x-message-ttl or dead-letter arguments: a message waits in its queue
# until a worker consumes it. Staleness is decided per message by its expires_at
# (see app.tasks.mail_sending_task). RabbitMQ treats queue arguments as immutable, so an
# existing local broker volume declared with the old arguments must be recreated.
barua_queue = Queue(
    name=BARUA_QUEUE_NAME,
    routing_key=BARUA_ROUTING_KEY_NAME,
    exchange=barua_exchange,
)

barua_error_queue = Queue(
    name=BARUA_ERROR_QUEUE_NAME,
    routing_key=BARUA_ERROR_ROUTING_KEY_NAME,
    exchange=barua_error_exchange,
)

barua_analytics_queue = Queue(
    name=BARUA_ANALYTICS_QUEUE_NAME,
    routing_key=BARUA_ANALYTICS_ROUTING_KEY_NAME,
    exchange=barua_analytics_exchange,
)
