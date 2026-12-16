"""Offline release checks. Run python3 -B -m unittest discover -s scripts -p test_release.py."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.root = Path(temp.name)
        for name in ("manifest.json", "frontend/package.json", "backend/pyproject.toml"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes((release.versions.ROOT / name).read_bytes())
        for mock in (patch.object(release.versions, "ROOT", self.root), patch.dict(os.environ)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_versions(self):
        os.environ["VERSION"] = "1.2.3"
        for action, version in (("set", "1.2.3"), ("patch", "1.2.4"),
                                ("minor", "1.3.0"), ("major", "2.0.0")):
            release.main("version-" + action)
            self.assertEqual(release.versions.current(), version)
            release.versions.sync(version)
        os.environ["VERSION"] = "01.2.3"
        with self.assertRaises(ValueError):
            release.main("version-set")
        self.assertEqual(release.versions.current(), "2.0.0")

    def test_guards(self):
        responses = {"status": "", "branch": "main", "rev-parse": "abc",
                     "ls-remote": "abc\trefs/heads/main", "tag": "", "api": ""}
        with patch.object(release, "run", side_effect=lambda *args: responses[args[1]]):
            for key, value in (("status", "?? file"), ("branch", "topic"), ("rev-parse", "old"),
                               ("ls-remote", "old\trefs/heads/main"), ("tag", "v1.2.3"),
                               ("api", "1.2.3"), ("ls-remote", "abc\trefs/heads/main\nx\trefs/tags/v1.2.3")):
                with self.subTest(key=key), patch.dict(responses, {key: value}), self.assertRaises(ValueError):
                    release.check_origin("main", "abc", "1.2.3")

    def test_publish(self):
        job = dict(headSha="abc", status="completed", conclusion="success", url="url", databaseId=1)
        manifest = dict(version="1.2.3", git_commit="abc")
        published = []

        def command(tool, verb, *args):
            if verb == "run" and args[0] == "list":
                return json.dumps([job])
            if verb == "run" and args[0] == "download":
                (Path(args[-1]) / "release-manifest.json").write_text(json.dumps(manifest))
                return ""
            if verb == "release":
                published.append(args)
                return "url"
            return {"status": "", "remote": "git@github.com:org/repo.git",
                    "repo": "main", "rev-parse": "abc"}[verb]

        with patch.object(release, "run", command), patch.object(release, "check_origin"), \
                patch("sys.stdin.isatty", return_value=True), patch("builtins.input") as prompt:
            prompt.return_value = "no"
            with self.assertRaises(ValueError):
                release.remote("release", "1.2.3")
            prompt.return_value = "PUBLISH v1.2.3"
            for target, change in ((job, {"conclusion": "failure"}), (job, {"status": "queued"}),
                                   (manifest, {"git_commit": "old"}), (manifest, {"version": "1.0.0"})):
                with patch.dict(target, change), self.assertRaises(ValueError):
                    release.remote("release", "1.2.3")
            self.assertFalse(published)
            release.remote("release", "1.2.3")
            self.assertEqual(published[0][:2], ("create", "v1.2.3"))
            self.assertEqual(published[0][3:5], ("--target", "abc"))
