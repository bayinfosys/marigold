"""Queue and notification backend interfaces.

Implementations are in backend/messaging/.

Queue: each message is delivered to one consumer, and redelivered if it
is not deleted before its visibility timeout.

Notification: each message is delivered to current subscribers. Delivery
to others is not guaranteed.
"""

from typing import NamedTuple


class QueueContent(NamedTuple):
    """Messages of a queue. oldest_at is the ISO 8601 time at which the oldest waiting message was sent."""

    waiting: int
    running: int
    oldest_at: str | None


class QueueBackend:
    """Point-to-point work queue. Messages are retained until deleted."""

    def send(self, queue: str, payload: dict, message_id: str = None) -> str:
        """Enqueue a message. Return the message ID.

        Args:
            queue:      Queue name, created with create_queue().
            payload:    JSON-serialisable dictionary.
            message_id: Message ID. Generated when omitted.
        """
        raise NotImplementedError

    def receive(self, queue: str, visibility_seconds: int = 300) -> tuple[dict | None, str | None]:
        """Dequeue one message.

        The message is hidden for visibility_seconds, then redelivered unless
        deleted.

        Args:
            queue:              Queue name.
            visibility_seconds: Visibility timeout. Set above the expected
                                processing time. Default: 300.

        Returns:
            (payload, receipt_handle), or (None, None) if the queue is empty.
        """
        raise NotImplementedError

    def delete(self, queue: str, receipt_handle: str) -> None:
        """Delete a processed message.

        Args:
            queue:          Queue name.
            receipt_handle: Value returned by receive().
        """
        raise NotImplementedError

    def extend_visibility(self, queue: str, receipt_handle: str, visibility_seconds: int) -> None:
        """Renew the visibility timeout of a claimed message.

        Args:
            queue:              Queue name.
            receipt_handle:     Value returned by receive().
            visibility_seconds: New timeout, from now.
        """
        raise NotImplementedError

    def depth(self, queue: str) -> int:
        """Return the approximate number of visible messages.

        Args:
            queue: Queue name.
        """
        raise NotImplementedError

    def content(self, queue: str) -> QueueContent:
        """Count the waiting messages, and the messages claimed and not deleted.

        Args:
            queue: Queue name.
        """
        raise NotImplementedError

    def create_queue(self, queue: str) -> None:
        """Create a queue. Idempotent.

        Args:
            queue: Queue name.
        """
        raise NotImplementedError


class NotificationBackend:
    """Publish/subscribe bus. Delivers to current subscribers."""

    def publish(self, topic: str, payload: dict) -> None:
        """Publish a message to a topic.

        Args:
            topic:   Topic name, created with create_topic().
            payload: JSON-serialisable dictionary.
        """
        raise NotImplementedError

    def create_topic(self, topic: str) -> None:
        """Create a topic. Idempotent.

        Args:
            topic: Topic name.
        """
        raise NotImplementedError
