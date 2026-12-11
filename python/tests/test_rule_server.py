import socket
import unittest

from app.bridge.rule_server import BUILD_DIR, RuleServer


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class RuleServerTest(unittest.TestCase):
    def test_reports_missing_binary(self):
        server = RuleServer(f"http://127.0.0.1:{free_port()}")
        server._binary = None
        self.assertIn("не зібраний", server.ensure_running())

    def test_does_not_start_remote_server(self):
        server = RuleServer("http://192.0.2.1:8080")
        self.assertIn("не відповідає", server.ensure_running())

    @unittest.skipUnless((BUILD_DIR / "rule_server").is_file(), "C++-сервер не зібраний")
    def test_starts_and_stops_local_server(self):
        server = RuleServer(f"http://127.0.0.1:{free_port()}")
        self.assertIn("запущено автоматично", server.ensure_running())
        self.assertTrue(server.is_running())
        self.assertIn("уже працює", server.ensure_running())
        server.stop()
        self.assertFalse(server.is_running())


if __name__ == "__main__":
    unittest.main()
