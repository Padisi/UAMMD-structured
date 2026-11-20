"""Plugin support on the pyUAMMD side (no GPU needed: the .so is a dummy file)."""

import importlib
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

import pyUAMMD
from pyUAMMD import plugins
from pyUAMMD.Interactors import Bond2

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SRC = ROOT / "Examples/plugins/quartic/src"

spec = importlib.util.spec_from_file_location("uammd_schema", ROOT / "devtools/schema/uammd_schema.py")
uammd_schema = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uammd_schema)


@pytest.fixture
def quartic(tmp_path, monkeypatch):
    """Generate the example plugin package into tmp_path and import it."""
    pkg = tmp_path / "uammd_quartic_test"
    rc = uammd_schema.main(["plugin", "--name", "quartic_test", "--version", "0.1.0",
                            "--library", "libquartic_test.so", "--src", str(EXAMPLE_SRC),
                            "--out", str(pkg)])
    assert rc == 0
    (pkg / "libquartic_test.so").write_bytes(b"")  # not loaded in these tests
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(plugins, "_registry", {})
    mod = importlib.import_module("uammd_quartic_test.Interactors.Bond2")
    yield mod
    for name in [m for m in sys.modules if m.startswith("uammd_quartic_test")]:
        del sys.modules[name]


def test_generated_class_is_tagged(quartic):
    q = quartic.Quartic(ids=[(0, 1)], K2=1, K4=2, r0=1)
    assert q._spec["plugin"] == "quartic_test"
    assert q.to_dict()["type"] == ["Bond2", "Quartic"]
    assert q.to_dict()["labels"] == ["id_i", "id_j", "K2", "K4", "r0"]


def test_add_records_plugin_once(quartic):
    sim = pyUAMMD.simulation()
    sim.add(Bond2.Harmonic(ids=[(0, 1)], K=1, r0=1))
    assert "plugins" not in sim                     # core components need nothing
    sim.add(quartic.Quartic(ids=[(0, 1)], K2=1, K4=2, r0=1))
    sim.add(quartic.Quartic(ids=[(1, 2)], K2=1, K4=2, r0=1))
    section = sim["plugins"]
    assert section["labels"] == ["name", "version", "path"]
    assert len(section["data"]) == 1
    name, version, path = section["data"][0]
    assert (name, version) == ("quartic_test", "0.1.0")
    assert path.endswith("uammd_quartic_test/libquartic_test.so")


def test_append_merges_plugins(quartic):
    a, b = pyUAMMD.simulation(), pyUAMMD.simulation()
    b.add(quartic.Quartic(ids=[(0, 1)], K2=1, K4=2, r0=1))
    plugins.merge_sections(a.sim, b.sim)
    plugins.merge_sections(a.sim, b.sim)
    assert [r[0] for r in a["plugins"]["data"]] == ["quartic_test"]


def test_resolve_by_search_path(tmp_path, monkeypatch):
    monkeypatch.setattr(plugins, "_registry", {})
    (tmp_path / "libfoo.so").write_bytes(b"")
    monkeypatch.setenv("UAMMD_STRUCTURED_PLUGIN_PATH", str(tmp_path))
    assert plugins.resolve("foo", "/does/not/exist.so") == tmp_path / "libfoo.so"
    with pytest.raises(FileNotFoundError):
        plugins.resolve("bar")


def test_plugin_cannot_redefine_core_component(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    text = (EXAMPLE_SRC / "Quartic.cu").read_text().replace("Quartic]", "Harmonic]")
    (src / "X.cu").write_text(text)
    rc = uammd_schema.main(["plugin", "--name", "x", "--version", "0", "--library", "libx.so",
                            "--src", str(src), "--out", str(tmp_path / "out")])
    assert rc == 1
    assert "already exists in the core" in capsys.readouterr().err
