"""Exercise disk persistence and fail-closed Render startup without a host."""
from pathlib import Path
import stat

import pytest

from deploy.render_start import prepare_storage, runtime_environment, uvicorn_command


def test_new_release_and_repeat_start_preserve_existing_data(tmp_path):
    disk = tmp_path / "disk"
    cache = disk / "data_cache"
    cache.mkdir(parents=True)
    (cache / "saved.json").write_text("previous reports")
    first = tmp_path / "first-release"
    first.mkdir()
    prepare_storage(first, disk)
    prepare_storage(first, disk)
    (first / "results/new.csv").write_text("new report")

    second = tmp_path / "second-release"
    second.mkdir()
    prepare_storage(second, disk)
    assert (second / "data_cache/saved.json").read_text() == "previous reports"
    assert (second / "results/new.csv").read_text() == "new report"
    assert stat.S_IMODE((disk / "private").stat().st_mode) == 0o700


@pytest.mark.parametrize("existing", ["file", "directory", "wrong_link", "broken_link"])
def test_startup_never_replaces_old_engine_paths(tmp_path, existing):
    root, disk = tmp_path / "release", tmp_path / "disk"
    root.mkdir()
    source = root / "data_cache"
    if existing == "file":
        source.write_text("keep this")
    elif existing == "directory":
        source.mkdir()
        (source / "keep.json").write_text("keep this")
    else:
        other = tmp_path / "other"
        if existing == "wrong_link":
            other.mkdir()
            (other / "keep.json").write_text("keep this")
        source.symlink_to(other)
    with pytest.raises(ValueError):
        prepare_storage(root, disk)
    assert source.exists() or source.is_symlink()
    assert not (root / "results").exists()
    assert not disk.exists()


def test_rejects_disk_destination_links_and_recursive_storage(tmp_path):
    root, disk, elsewhere = tmp_path / "release", tmp_path / "disk", tmp_path / "other"
    root.mkdir()
    disk.mkdir()
    elsewhere.mkdir()
    (disk / "results").symlink_to(elsewhere)
    with pytest.raises(ValueError):
        prepare_storage(root, disk)
    assert not (root / "data_cache").exists()
    with pytest.raises(ValueError):
        prepare_storage(root, root / "data_cache/disk")


def test_rejects_private_directory_link_before_creating_engine_links(tmp_path):
    root, disk = tmp_path / "release", tmp_path / "disk"
    root.mkdir()
    disk.mkdir()
    (disk / "private").symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError):
        prepare_storage(root, disk)
    assert not (root / "data_cache").exists()
    assert not (disk / "data_cache").exists()


def test_runtime_defaults_preserve_private_account_and_portfolio_locations(tmp_path):
    disk = tmp_path / "disk"
    original = {"MYALGO_ALLOW_LOCAL_SETUP": "1", "SOME_PRIVATE_VALUE": "kept"}
    environment = runtime_environment(disk, original)
    assert original["MYALGO_ALLOW_LOCAL_SETUP"] == "1"
    assert environment["MYALGO_ALLOW_LOCAL_SETUP"] == "0"
    assert environment["SOME_PRIVATE_VALUE"] == "kept"
    assert Path(environment["KITE_SESSION_PATH"]).parent == disk / "private"
    for name in ("KITE_SESSION_PATH", "MYALGO_ADMIN_DB", "MYALGO_USERS_DB"):
        assert Path(environment[name]).is_relative_to(disk)
    with pytest.raises(ValueError):
        runtime_environment(disk, {"MYALGO_ADMIN_DB": str(tmp_path / "ephemeral.sqlite3")})


@pytest.mark.parametrize("port", ["0", "65536", "12;touch-file", "not-a-port", "-1", ""])
def test_rejects_invalid_ports_without_launching_a_shell(port):
    with pytest.raises(ValueError):
        uvicorn_command(port)


def test_server_command_uses_render_port_and_one_worker():
    command = uvicorn_command("12345", python="/chosen/python")
    assert command[:4] == ["/chosen/python", "-m", "uvicorn", "backend.main:app"]
    assert command[command.index("--port") + 1] == "12345"
    assert command[command.index("--workers") + 1] == "1"
