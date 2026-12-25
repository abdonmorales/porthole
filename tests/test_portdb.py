"""Tests for the limits of portage's database, with an overlay that tries to block porthole.
These need Portage and its main repository."""

import os
import threading
import time

import pytest

EBUILD = 'EAPI=8\nDESCRIPTION="x"\nHOMEPAGE="https://example.org"\nLICENSE="GPL-2"\nSLOT="0"\nKEYWORDS="amd64"\n'
LOOP = "while :; do :; done\n"
# ebuilds that need too long or too much, or that can't be read at all
HOSTILE = {
    "loop": LOOP,
    "sleep": "sleep 1000\n",
    "ignores-signals": "trap '' TERM INT HUP PIPE\n" + LOOP,
    "background": "while :; do :; done &\n",
    "children": "for i in 1 2 3; do (while :; do sleep 0.1; done) & done; wait\n",
    "metadata": 'x=$(printf "%01000000d" 0); while :; do echo "A=$x" >&${PORTAGE_PIPE_FD}; done\n',
    "stopped": "kill -STOP $$\n",
}


@pytest.fixture
def module(prefs):
    from porthole.backends import portdb

    return portdb


@pytest.fixture
def overlay(tmp_path):
    path = tmp_path / "overlay"
    for name, content in {
        "profiles/repo_name": "hostile\n",
        "profiles/categories": "a\n",
        "metadata/layout.conf": "masters = gentoo\nthin-manifests = true\nsign-manifests = false\n",
    }.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(content)
    return path


@pytest.fixture
def make_portdb(module, overlay, tmp_path, monkeypatch):
    """returns a function that creates a limited database with the overlay"""
    import portage

    main = portage.settings.repositories.mainRepoLocation()
    if not main or not os.path.isdir(main + "/profiles"):
        pytest.skip("there is no package tree")
    created = []

    def make(ready=lambda names: None):
        env = dict(os.environ, PORTAGE_DEPCACHEDIR=str(tmp_path / "cache"),
                   # another user can't read the files of this test
                   FEATURES="-userpriv -usersandbox -sandbox -ipc-sandbox -network-sandbox -pid-sandbox",
                   PORTAGE_REPOSITORIES="[DEFAULT]\nmain-repo = gentoo\n[gentoo]\nlocation = %s\n[hostile]\nlocation = %s\n"
                   % (main, overlay))
        portdb = portage.portdbapi(mysettings=portage.config(env=env))
        module.LimitedPortdb.limit(portdb, ready)
        created.append(portdb)
        return portdb

    yield make
    for portdb in created:
        portdb.close()


def add_ebuild(overlay, name, text="", version="1"):
    path = overlay / "a" / name / ("%s-%s.ebuild" % (name, version))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(EBUILD + text)
    return path


def ebuild_processes():
    """the ebuilds of the overlay that are still running"""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/environ" % pid, "rb") as f:
                if b"hostile" in f.read() and b"depend" in open("/proc/%s/cmdline" % pid, "rb").read():
                    found.append(pid)
        except OSError:
            continue
    return found


def in_thread(function, *args):
    """call it like a reader does, portage's result depends on the thread"""
    results = []

    def run():
        try:
            results.append(function(*args))
        except Exception as e:
            results.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(60)
    assert not thread.is_alive(), "it hangs"
    return results[0]


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_ebuild_that_does_not_end(module, overlay, make_portdb, monkeypatch, name):
    """portage waits for it as long as it takes"""
    monkeypatch.setattr(module, "TIME_LIMIT", 2)
    add_ebuild(overlay, "bad", HOSTILE[name])
    add_ebuild(overlay, "bad", version="2")
    portdb = make_portdb()
    start = time.monotonic()
    in_thread(portdb.xmatch, "match-all", "a/bad")
    assert time.monotonic() - start < 10
    assert "a/bad-2" in in_thread(portdb.xmatch, "match-all", "a/bad")
    assert not ebuild_processes() and not module.LimitedMetadataPhase.running


def test_window_does_not_wait(module, overlay, make_portdb, monkeypatch):
    """a slow ebuild runs in a thread, and the window gets to know when it is done"""
    monkeypatch.setattr(module, "WINDOW_TIME_LIMIT", 1)
    monkeypatch.setattr(module, "REPORT_INTERVAL", 0)
    ready = []
    add_ebuild(overlay, "slow", "while (( SECONDS < 4 )); do :; done\n")
    portdb = make_portdb(ready.append)
    start = time.monotonic()
    assert portdb.xmatch("match-all", "a/slow") == []
    assert portdb.xmatch("match-all", "a/slow") == []
    assert time.monotonic() - start < 3
    while not ready:
        assert time.monotonic() - start < 30, "timeout"
        time.sleep(0.05)
    assert ready == [{"a/slow"}]
    start = time.monotonic()
    assert portdb.xmatch("match-all", "a/slow") == ["a/slow-1"]
    assert time.monotonic() - start < 1


def test_window_waits_only_once(module, overlay, make_portdb, monkeypatch):
    """many ebuilds that are a bit slow must not add up"""
    monkeypatch.setattr(module, "WINDOW_TIME_LIMIT", 1)
    names = ["p%d" % x for x in range(10)]
    for name in names:
        add_ebuild(overlay, name, "sleep 0.6\n")
    portdb = make_portdb()
    start = time.monotonic()
    for name in names:
        portdb.xmatch("match-all", "a/" + name)
    assert time.monotonic() - start < 3.5


@pytest.mark.parametrize("kind", ["zero", "fifo", "directory", "large", "cache", "kernel"])
def test_ebuild_that_can_not_be_read(module, overlay, make_portdb, monkeypatch, kind):
    """portage would read it until the memory is full, or wait forever"""
    monkeypatch.setattr(module, "MAX_FILE_SIZE", 100000)
    path = add_ebuild(overlay, "bad")
    add_ebuild(overlay, "bad", version="2")
    if kind == "cache":
        path = overlay / "metadata" / "md5-cache" / "a" / "bad-1"
        path.parent.mkdir(parents=True)
        path.symlink_to("/dev/zero")
    elif kind == "large":
        path.write_text(EBUILD + "#" * 200000)
    else:
        path.unlink()
        if kind == "fifo":
            os.mkfifo(path)
        elif kind == "directory":
            path.mkdir()
        else:
            path.symlink_to({"zero": "/dev/zero", "kernel": "/proc/kmsg"}[kind])
    portdb = make_portdb()
    assert portdb.xmatch("match-all", "a/bad") == ["a/bad-2"]
    assert portdb.findname("a/bad-1") is None


def test_endless_eclass(module, overlay, make_portdb):
    (overlay / "eclass").mkdir()
    (overlay / "eclass" / "endless.eclass").symlink_to("/dev/zero")
    add_ebuild(overlay, "bad", "inherit endless\n")
    portdb = make_portdb()
    assert portdb.xmatch("match-all", "a/bad") == []


@pytest.mark.parametrize("thread", [False, True])
def test_ebuild_that_can_not_be_started(module, overlay, make_portdb, monkeypatch, capsys, thread):
    """portage waits forever for the end of it, e.g. when the disk is full"""
    from _emerge import EbuildMetadataPhase

    def mkdtemp(*args, **kwargs):
        raise OSError(28, "No space left on device")

    add_ebuild(overlay, "bad")
    portdb = make_portdb()
    with monkeypatch.context() as patch:
        patch.setattr(EbuildMetadataPhase.tempfile, "mkdtemp", mkdtemp)
        call = in_thread if thread else (lambda function, *args: function(*args))
        assert call(portdb.xmatch, "match-all", "a/bad") == []
    assert "No space left" in capsys.readouterr().err
    assert portdb.xmatch("match-all", "a/bad") == ["a/bad-1"]  # it is not remembered


def test_settings_of_the_threads(module, make_portdb):
    """portage changes them, two threads at once got the wrong result or an error"""
    portdb = make_portdb()
    first, second = in_thread(lambda: (portdb.doebuild_settings, portdb.doebuild_settings))
    assert first is second and first is not portdb.doebuild_settings
    assert portdb.doebuild_settings is portdb.doebuild_settings


def test_quit_while_an_ebuild_runs(module, overlay, make_portdb, monkeypatch):
    monkeypatch.setattr(module.LimitedMetadataPhase, "exiting", False)
    add_ebuild(overlay, "bad", LOOP)
    portdb = make_portdb()
    thread = threading.Thread(target=in_thread, args=(portdb.xmatch, "match-all", "a/bad"), daemon=True)
    thread.start()
    end = time.monotonic() + 10
    while not ebuild_processes():
        assert time.monotonic() < end, "timeout"
        time.sleep(0.05)
    module.LimitedMetadataPhase.kill_all()
    thread.join(10)
    assert not thread.is_alive() and not ebuild_processes()


@pytest.mark.parametrize("path, target", [
    ("profiles/package.mask", "/dev/zero"),
    ("metadata/layout.conf", "/dev/zero"),
    ("metadata/layout.conf/x", "/dev/zero"),
    ("profiles/package.mask/x", "/dev/full"),
])
def test_profile_without_an_end(module, overlay, path, target):
    """portage reads these when it starts, it filled the memory"""
    module.check_repository(str(overlay))
    path = overlay / path
    if path.parent.is_file():
        path.parent.unlink()
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    path.symlink_to(target)
    with pytest.raises(module.RepositoryError, match=path.name):
        module.check_repository(str(overlay))


def test_profile_with_links(module, overlay):
    (overlay / "profiles" / "circle").symlink_to(".")
    (overlay / "profiles" / "missing").symlink_to("/does/not/exist")
    module.check_repository(str(overlay))


def test_profile_with_too_many_files(module, overlay, monkeypatch):
    """an endless file must not be able to hide behind them"""
    monkeypatch.setattr(module, "MAX_PROFILE_FILES", 20)
    for number in range(21):
        (overlay / "profiles" / ("file%d" % number)).touch()
    with pytest.raises(module.RepositoryError, match="profiles"):
        module.check_repository(str(overlay))


def test_profile_with_large_files(module, overlay):
    """each one is small enough, but not all of them"""
    (overlay / "profiles" / "package.mask").mkdir()
    for number in range(4):
        module.check_repository(str(overlay))
        with open(overlay / "profiles" / "package.mask" / str(number), "wb") as f:
            f.truncate(module.MAX_PROFILE_SIZE - 10)
    with pytest.raises(module.RepositoryError, match="profiles"):
        module.check_repository(str(overlay))


def test_repos_conf(module, overlay, portage_config, monkeypatch):
    checked = []
    monkeypatch.setattr(module, "check_repository", checked.append)
    monkeypatch.setattr(module, "GLOBAL_CONFIG_PATH", str(portage_config / "global"))
    module.check_repositories()
    (portage_config / "repos.conf").mkdir()
    (portage_config / "repos.conf" / "a.conf").write_text("[DEFAULT]\nmain-repo = a\n[a]\nlocation = /a%b\n[b]\nauto-sync = no\n")
    (portage_config / "repos.conf" / "b.conf").symlink_to("/dev/zero")
    module.check_repositories()
    assert checked == ["/a%b"]
    (portage_config / "repos.conf" / "a.conf").write_text("nonsense")
    module.check_repositories()


def test_normal_files(module, tmp_path):
    path = tmp_path / "x"
    path.write_text("x")
    assert module.usable_file(str(path)) and not module.is_endless(str(path))
    assert not module.usable_file(str(tmp_path)) and not module.usable_file(str(tmp_path / "missing"))
    assert not module.is_endless(str(tmp_path / "missing"))
