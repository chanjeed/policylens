import os
import unittest
from unittest.mock import patch

import compose_start


class ComposeStartTest(unittest.TestCase):
    def test_provider_selection(self):
        for action in ("start", "restart"):
            for paid in (False, True):
                with self.subTest(action=action, paid=paid):
                    self.check_start(action, paid)

    def check_start(self, action, paid):
        overlay = "ops/deepeval.compose.yaml"
        files = "compose.yaml:ops/medcpt.compose.yaml"
        with (
            patch.dict(os.environ, {"COMPOSE_FILE": files}, clear=True),
            patch("sys.stdin.isatty", return_value=True),
            patch("compose_start.credential", return_value=b"mock" if paid else None),
            patch("compose_start.subprocess.run") as build,
            patch("compose_start.os.execvpe") as start,
        ):
            compose_start.main(action, "make")
        _, args, env = start.call_args.args
        self.assertEqual("OPENAI_API_KEY" in env, paid)
        self.assertEqual(" ".join(args).count(overlay), int(paid))
        self.assertEqual(build.called, paid or action == "restart")
        if build.called:
            command = build.call_args.args[0]
            self.assertNotIn("OPENAI_API_KEY", build.call_args.kwargs["env"])
            self.assertEqual(command[-1], "build" if action == "restart" else "_build-api")
            self.assertEqual(overlay in " ".join(command), paid)
            if paid:
                self.assertIn(f"COMPOSE_FILE={files}:", " ".join(command))


if __name__ == "__main__":
    unittest.main()
