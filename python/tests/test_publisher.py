import asyncio
import unittest

from app.delivery.base import DeliveryChannel, DigestPublisher
from app.digest.digest import DigestBuilder


class BrokenChannel(DeliveryChannel):
    async def deliver(self, digest):
        raise RuntimeError("немає мережі")


class RecordingChannel(DeliveryChannel):
    def __init__(self):
        self.received = []

    async def deliver(self, digest):
        self.received.append(digest)


class DigestPublisherTest(unittest.TestCase):
    def test_broken_channel_does_not_stop_others(self):
        publisher = DigestPublisher()
        recording = RecordingChannel()
        publisher.subscribe(BrokenChannel())
        publisher.subscribe(recording)
        digest = DigestBuilder().build([], "python")
        asyncio.run(publisher.publish(digest))
        self.assertEqual(recording.received, [digest])


if __name__ == "__main__":
    unittest.main()
