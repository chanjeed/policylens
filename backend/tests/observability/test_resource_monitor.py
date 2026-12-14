"""Offline checks for the host sampler and Ollama throughput metrics."""

import json
import subprocess

import pytest

from app.observability import resource_monitor as monitor
from app.observability.telemetry import span


ROW = {"CPUPerc": "254.10%", "MemUsage": "1.5GiB / 8GiB", "MemPerc": "18.75%",
       "Name": "private-container", "ID": "private-id"}


def test_sample_once(monkeypatch, exporter, capsys):
    monkeypatch.setenv("DOCKER_HOST", "tcp://external.invalid")
    monkeypatch.setenv("POLICYLENS_TRACE_ROLE", "monitor")

    def stats(command, **kwargs):
        assert command[1] == "--host" and command[2].startswith("unix:///")
        assert command[-1] == "policylens-demo-ollama-1"
        assert "DOCKER_HOST" not in kwargs["env"]
        assert kwargs["timeout"] > 0
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(ROW))

    monkeypatch.setattr(subprocess, "run", stats)
    assert monitor.main(["--container", "policylens-demo-ollama-1", "--once"]) == 0
    sample = json.loads(capsys.readouterr().out)
    assert sample == {"cpu_percent": 254.1, "memory_bytes": 1536 * 1024**2,
                      "memory_limit_bytes": 8 * 1024**3, "memory_percent": 18.75}
    resource, = exporter.get_finished_spans()
    assert resource.name == "ollama.resources" and resource.parent is None
    assert sample.items() <= resource.attributes.items()
    assert "private-" not in resource.to_json()


@pytest.mark.parametrize("patch", [
    {"CPUPerc": "NaN%"}, {"MemUsage": "0B / 0B"}, {"MemPerc": "101%"}, {"MemUsage": "unknown"},
])
def test_invalid_stats(patch):
    with pytest.raises(ValueError):
        monitor.parse_stats(json.dumps(ROW | patch))


def test_failed_sample_does_not_report_zero(monkeypatch, exporter, capsys):
    monkeypatch.setenv("POLICYLENS_TRACE_ROLE", "monitor")

    def fail(container):
        raise OSError("private-docker-error")

    monkeypatch.setattr(monitor, "collect_stats", fail)
    assert monitor.main(["--container", "policylens-ollama-1", "--once"]) == 1
    log = capsys.readouterr()
    assert not log.out and log.err and "private-" not in log.err
    assert not exporter.get_finished_spans()


@pytest.mark.parametrize("invalid", [0, -1, None, True, "1", float("nan"), 2**63])
def test_invalid_inference_metrics(exporter, invalid):
    with span("embedding.batch") as batch:
        batch.inference_metrics({"eval_count": 4, "eval_duration": invalid,
                                 "prompt_eval_count": invalid, "prompt_eval_duration": 100})
    recorded, = exporter.get_finished_spans()
    assert "output_tokens_per_second" not in recorded.attributes
    assert "prompt_tokens_per_second" not in recorded.attributes
