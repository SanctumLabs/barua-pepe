import json
import os
import subprocess
import sys
import time
import uuid
from http.client import HTTPConnection

import pika


BROKER_HOST = os.environ.get("BROKER_HOST", "localhost")
BROKER_PORT = int(os.environ.get("BROKER_PORT", "5672"))
BROKER_USER = os.environ.get("BROKER_USER", "barua-dlx-test")
BROKER_PASSWORD = os.environ.get("BROKER_PASSWORD", "barua-dlx-test-password")

QUEUE = "barua-queue"
MAILHOG_API = ("localhost", 8025)

# How long the message waits with no consumer. Brian's acceptance criterion is 10 minutes
# (BARUA_QUEUE_WAIT_SECONDS=600). The default is 3x the old 5 s queue TTL: RabbitMQ only
# expires a message through a queue x-message-ttl or a per-message expiration, and the
# test asserts neither is present, so a message that survives this wait survives any wait.
WAIT_SECONDS = float(os.environ.get("BARUA_QUEUE_WAIT_SECONDS", "15"))


def wait_for_broker(host, port, timeout=60.0):
    start = time.time()
    while time.time() - start < timeout:
        try:
            connection = pika.BlockingConnection(
                pika.ConnectionParameters(
                    host=host,
                    port=port,
                    credentials=pika.PlainCredentials(BROKER_USER, BROKER_PASSWORD),
                    connection_attempts=1,
                    socket_timeout=2,
                )
            )
            connection.close()
            return True
        except pika.exceptions.AMQPConnectionError:
            time.sleep(0.5)
    return False


def configure_broker_user(timeout=60.0):
    base_command = ["docker", "compose", "exec", "-T", "broker", "rabbitmqctl"]
    deadline = time.time() + timeout
    last_error = ""

    while time.time() < deadline:
        result = subprocess.run(
            [*base_command, "add_user", BROKER_USER, BROKER_PASSWORD],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            break

        result = subprocess.run(
            [*base_command, "change_password", BROKER_USER, BROKER_PASSWORD],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            break

        last_error = result.stderr or result.stdout
        time.sleep(0.5)
    else:
        raise RuntimeError(f"Could not configure RabbitMQ test user: {last_error}")

    subprocess.check_call(
        [
            *base_command,
            "set_permissions",
            "-p",
            "/",
            BROKER_USER,
            ".*",
            ".*",
            ".*",
        ]
    )


def wait_for_rabbitmq(timeout=60.0):
    deadline = time.time() + timeout
    last_error = ""

    while time.time() < deadline:
        connection = HTTPConnection(BROKER_HOST, 15672, timeout=2)
        try:
            connection.request("GET", "/api/overview")
            response = connection.getresponse()
            response.read()
            if response.status in (200, 401):
                return
            last_error = f"RabbitMQ management API returned HTTP {response.status}"
        except OSError as error:
            last_error = str(error)
        finally:
            connection.close()
        time.sleep(0.5)

    raise RuntimeError(f"RabbitMQ did not become ready: {last_error}")


def wait_for_message(channel, queue, timeout=10.0, poll_interval=0.1, auto_ack=False):
    deadline = time.monotonic() + timeout
    while True:
        result = channel.basic_get(queue=queue, auto_ack=auto_ack)
        if result[0] is not None:
            return result

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return result
        time.sleep(min(poll_interval, remaining))


def mailhog(method, path):
    connection = HTTPConnection(*MAILHOG_API, timeout=5)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        body = response.read()
        return json.loads(body) if body else None
    finally:
        connection.close()


def wait_for_mailhog(timeout=60.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            mailhog("GET", "/api/v2/messages")
            return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError("MailHog did not become ready")


def delivered_subjects():
    messages = mailhog("GET", "/api/v2/messages")["items"]
    return [message["Content"]["Headers"]["Subject"][0] for message in messages]


def app_environment():
    """
    Environment for the publishing process and the worker, pointed at the compose services.
    Broker and backend URL overrides set by other test modules (e.g. BROKER_URL=memory://)
    are dropped: the Celery CLI would read them and the worker would not use RabbitMQ.
    """
    inherited = {
        key: value
        for key, value in os.environ.items()
        if key not in ("BROKER_URL", "RESULT_BACKEND") and not key.startswith("CELERY_")
    }
    return {
        **inherited,
        "BROKER_HOST": BROKER_HOST,
        "BROKER_PORT": str(BROKER_PORT),
        "BROKER_USER": BROKER_USER,
        "BROKER_PASSWORD": BROKER_PASSWORD,
        "RESULT_BACKEND_HOST": "localhost",
        "RESULT_BACKEND_USERNAME": "",
        "RESULT_BACKEND_PASSWORD": "",
        "MAIL_SMTP_ENABLED": "True",
        "MAIL_SERVER": "localhost",
        "MAIL_PORT": "1025",
        "SENTRY_ENABLED": "False",
    }


def open_connection():
    return pika.BlockingConnection(
        pika.ConnectionParameters(
            host=BROKER_HOST,
            port=BROKER_PORT,
            credentials=pika.PlainCredentials(BROKER_USER, BROKER_PASSWORD),
        )
    )


PUBLISH_SCRIPT = """
import sys
from app.application.email_dispatch import dispatch_email
from app.domain.entities import EmailRequest
from app.infra.adapters.celery_email_dispatcher import celery_email_dispatcher

dispatch_email(
    EmailRequest(
        sender={"email": "sender@example.com"},
        recipients=["recipient@example.com"],
        subject=sys.argv[1],
        message="queued without a consumer",
    ),
    celery_email_dispatcher,
)
"""


def test_message_waiting_without_consumer_is_delivered_once_a_worker_starts(tmp_path):
    """
    Publish a send request through the real dispatch path while no worker consumes
    barua-queue, let it wait, then start a worker and assert the email reaches MailHog.

    Requirements: Docker Compose v2. The test starts broker, cache and smtp with
    `docker compose up -d` and stops them at the end. A broker volume created before the
    queue TTL was removed still declares the old arguments; recreate it with
    `docker compose down -v` first.
    """
    subprocess.check_call(["docker", "compose", "up", "-d", "broker", "cache", "smtp"])

    connection = None
    worker = None
    worker_log_path = tmp_path / "worker.log"
    worker_log = worker_log_path.open("w")
    try:
        wait_for_rabbitmq()
        configure_broker_user()
        assert wait_for_broker(BROKER_HOST, BROKER_PORT), "RabbitMQ did not become available"
        wait_for_mailhog()
        mailhog("DELETE", "/api/v1/messages")

        connection = open_connection()
        channel = connection.channel()
        channel.queue_declare(queue=QUEUE, passive=True)
        channel.queue_purge(queue=QUEUE)
        # Close before the wait: an idle blocking connection misses heartbeats and the
        # broker drops it during a long wait.
        connection.close()

        subject = f"queued-{uuid.uuid4()}"
        subprocess.run(
            [sys.executable, "-c", PUBLISH_SCRIPT, subject],
            env=app_environment(),
            check=True,
        )

        time.sleep(WAIT_SECONDS)

        connection = open_connection()
        channel = connection.channel()
        declared = channel.queue_declare(queue=QUEUE, passive=True)
        assert declared.method.message_count == 1, "message did not survive the wait"
        method, properties, _ = channel.basic_get(queue=QUEUE, auto_ack=False)
        assert method is not None
        assert properties.expiration is None, "message carries a per-message TTL"
        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
        assert subject not in delivered_subjects()

        worker = subprocess.Popen(
            [
                sys.executable, "-m", "celery", "-A", "app.worker.celery_app", "worker",
                "-l", "info", "-Q", "barua-queue,barua-error-queue", "--concurrency=1",
            ],
            env=app_environment(),
            stdout=worker_log,
            stderr=subprocess.STDOUT,
        )

        deadline = time.monotonic() + 60
        while subject not in delivered_subjects():
            assert time.monotonic() < deadline, (
                "worker did not deliver the waiting message; worker output:\n"
                + worker_log_path.read_text()[-4000:]
            )
            time.sleep(1)
    finally:
        if worker is not None:
            worker.terminate()
            worker.wait(timeout=30)
        worker_log.close()
        if connection is not None and connection.is_open:
            connection.close()
        subprocess.check_call(["docker", "compose", "stop", "broker", "cache", "smtp"])
