"""Offline checks for the installed demo lifecycle."""

import os
import unittest
from unittest.mock import patch

import demo_stack as stack


class DemoStackTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, DOCKER_HOST="unix:///fake", OPENAI_API_KEY="")
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        self.state = "running"
        self.mode = "missing"

        def fake(*args, data=None):
            self.calls.append((args, data))
            if args[0] == "ps":
                return "\n".join(f"{name} {self.state}" for name in stack.STACK)
            if stack.PROBE in args:
                return self.mode
            if "import os; print(os.getuid(),os.getgid())" in args:
                return "1000 1000"
            return ""

        for mock in (patch.object(stack, "docker", fake), patch.object(stack.getpass, "getpass", return_value="dummy-test-value")):
            mock.start()
            self.addCleanup(mock.stop)

    def lifecycle(self):
        return [args for args, _ in self.calls if args[0] in {"start", "stop"}]

    def test_restart_order_and_stdin(self):
        stack.run("restart")
        self.assertEqual(self.lifecycle(), [("stop", n) for n in reversed(stack.STACK)] +
                         [("start", n) for n in stack.STACK])
        self.assertNotIn("dummy-test-value", str([args for args, _ in self.calls]))
        self.assertEqual([data for _, data in self.calls if data], [b"dummy-test-value"] * 2)

    def test_stop_has_no_prompt(self):
        stack.run("stop")
        stack.getpass.getpass.assert_not_called()
        self.assertEqual(self.lifecycle(), [("stop", n) for n in reversed(stack.STACK)])

    def test_start_from_stopped(self):
        self.state = "exited"
        stack.run("start")
        self.assertEqual(self.lifecycle(), [("start", n) for n in stack.STACK])

    def test_copilot_only(self):
        stack.run("restart-copilot")
        self.assertEqual(self.lifecycle(), [("stop", stack.FRONT), ("stop", stack.API),
                                            ("start", stack.API), ("start", stack.FRONT)])

    def test_reject_before_stop(self):
        stack.getpass.getpass.return_value = "invalid key"
        with self.assertRaises(ValueError):
            stack.run("restart")
        self.mode = "custom-endpoint"
        stack.getpass.getpass.return_value = "dummy-test-value"
        with self.assertRaises(RuntimeError):
            stack.run("restart")
        self.assertFalse(self.lifecycle())

    def test_no_remote_docker(self):
        os.environ["DOCKER_HOST"] = "tcp://example.invalid"
        with self.assertRaises(RuntimeError):
            stack.run("start")
        self.assertFalse(self.calls)

    def test_blank_selects_local(self):
        stack.getpass.getpass.return_value = ""
        def prepare(role, states):
            states[stack.LOCAL[role]] = "created"
        with patch.object(stack, "ensure_local", prepare):
            stack.run("start")
        self.assertEqual(self.lifecycle(), [("stop", n) for n in reversed(stack.LOCAL)] +
                         [("start", n) for n in stack.LOCAL.values()])
        self.assertFalse(any(data for _, data in self.calls))

    def test_key_switches_back_from_local(self):
        base = stack.docker
        def local(*args, data=None):
            if args[0] == "ps":
                return "\n".join([f"{n} exited" for n in stack.LOCAL] +
                                 [f"{n} running" for n in (*stack.STACK[:3], *stack.LOCAL.values())])
            return base(*args, data=data)
        with patch.object(stack, "docker", local):
            stack.run("start")
        self.assertEqual(self.lifecycle(), [("stop", n) for n in reversed(stack.LOCAL.values())] +
                         [("start", n) for n in stack.LOCAL])


if __name__ == "__main__":
    unittest.main()
