import json
from pathlib import Path

from app.worker import queues
from app.worker.celery_app import task_queues

DEFINITIONS = json.loads(
    (Path(__file__).parents[2] / "docker" / "rabbitmq_definitions.json").read_text()
)


def test_no_application_queue_has_a_message_ttl_or_dead_letter_arguments():
    for queue in task_queues:
        assert not queue.queue_arguments, queue.name


def test_definitions_declare_the_same_queues_without_arguments():
    configured = {queue["name"]: queue for queue in DEFINITIONS["queues"]}

    assert set(configured) == {queue.name for queue in task_queues}
    for queue in configured.values():
        assert queue["arguments"] == {}, queue["name"]


def test_definitions_bind_each_queue_to_its_exchange_and_routing_key():
    bindings = {
        (binding["source"], binding["routing_key"], binding["destination"])
        for binding in DEFINITIONS["bindings"]
    }

    assert bindings == {
        (queue.exchange.name, queue.routing_key, queue.name) for queue in task_queues
    }
    assert "barua-dead-letter-exchange" not in {
        exchange["name"] for exchange in DEFINITIONS["exchanges"]
    }
    assert queues.barua_queue.name == "barua-queue"
