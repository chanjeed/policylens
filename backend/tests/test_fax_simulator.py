"""Exercise the standalone FAX producer with temporary synthetic packets."""

from pathlib import Path

import pytest


@pytest.fixture
def simulator(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import fax_simulator

    return fax_simulator


def test_simulated_arrivals(simulator, tmp_path, monkeypatch, capsys):
    source = tmp_path / "packets"
    source.mkdir()
    (source / "b.pdf").write_bytes(b"second")
    (source / "a.PDF").write_bytes(b"first")
    (source / "ignored.txt").write_bytes(b"ignored")
    (source / "0.pdf").symlink_to(source / "b.pdf")
    delays = []
    monkeypatch.setattr(simulator.time, "sleep", delays.append)
    args = ["--root", str(tmp_path), "--source", str(source)]
    simulator.main(args)
    simulator.main(args + ["--count", "2"])
    simulator.main(args + ["--count", "3", "--interval", "0"])
    assert delays == [30]
    incoming = tmp_path / "incoming"
    arrivals = [incoming / name for name in capsys.readouterr().out.splitlines()]
    assert len(set(arrivals)) == 6
    assert set(incoming.iterdir()) == set(arrivals)
    assert [p.read_bytes() for p in arrivals] == [
        b"first", b"first", b"second", b"first", b"second", b"first",
    ]
    assert not arrivals[0].samefile(source / "a.PDF")
    assert (source / "b.pdf").read_bytes() == b"second"


def test_interrupted_copy_never_exposes_pdf(simulator, tmp_path, monkeypatch):
    packet = tmp_path / "packet.pdf"
    packet.write_bytes(b"example")
    incoming = tmp_path / "incoming"
    incoming.mkdir()

    def interrupt(source, staged):
        staged.write(source.read(1))
        assert not list(incoming.glob("*.pdf"))
        raise OSError("interrupted")

    monkeypatch.setattr(simulator.shutil, "copyfileobj", interrupt)
    with pytest.raises(OSError, match="interrupted"):
        simulator.deliver(packet, incoming)
    assert not list(incoming.iterdir())
    assert packet.read_bytes() == b"example"


@pytest.mark.parametrize("options", [[], ["--count", "0"], ["--interval", "-1"], ["--interval", "nan"]])
def test_invalid_inputs(simulator, tmp_path, options):
    if options:
        (tmp_path / "a.pdf").write_bytes(b"example")
    with pytest.raises(SystemExit) as error:
        simulator.main(["--root", str(tmp_path), "--source", str(tmp_path), *options])
    assert error.value.code == 2
    assert not (tmp_path / "incoming").exists()
