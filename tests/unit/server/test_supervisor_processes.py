"""How the supervisor starts, stops, restarts and answers for its workers, and how a pool's limit change is handled.
The control API is exercised over a real loopback HTTP server; the workers are stand-ins."""
import json
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, patch

import pytest

from prismarium.server import supervisor
from prismarium.server.supervisor import ResourceManager, Supervisor, Worker, _make_handler


class _Proc:
    def __init__(self, pid=4242, alive=True):
        self.pid, self._alive = pid, alive
        self.terminated = self.killed = False
        self.wait_timeouts = []

    def poll(self):
        return None if self._alive else 0

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True
        self._alive = False

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        if self._wait_raises:
            raise subprocess.TimeoutExpired("cmd", timeout)

    _wait_raises = False


class _StubWorker:
    def __init__(self, name, alive=True):
        self.name, self.restart_count, self.alive = name, 0, alive
        self.proc = _Proc()
        self.restarted = 0
        self._restart_lock = threading.Lock()

    def is_alive(self):
        return self.alive

    def restart(self):
        self.restarted += 1


@pytest.fixture
def control(monkeypatch):
    """A running control API: (base_url, supervisor, resources)."""
    resources = ResourceManager({"gpu": 1}, model_affinity=set())
    sup = Supervisor({"api": _StubWorker("api"), "kg": _StubWorker("kg", alive=False)}, resources)
    monkeypatch.setattr(supervisor, "_process_memory_mb", lambda pid: 12.5)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(sup))
    threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", sup, resources
    server.shutdown()


def _call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


# ── the control API ──────────────────────────────────────────────────────────

def test_status_lists_each_worker_the_pools_and_the_system(control):
    base, sup, _ = control
    sup.workers["api"].restart_count = 3
    sup._given_up.add("kg")
    status, body = _call(base, "/supervisor/status")
    assert status == 200
    assert body["api"] == {"pid": 4242, "alive": True, "restart_count": 3, "memory_mb": 12.5, "given_up": False}
    assert body["kg"]["alive"] is False and body["kg"]["memory_mb"] is None and body["kg"]["given_up"] is True
    assert "gpu" in body["resources"]
    assert "cpu_count" in body["system"]


def test_an_unknown_path_is_404_for_get_and_post(control):
    base, *_ = control
    assert _call(base, "/nope")[0] == 404
    assert _call(base, "/supervisor/nope", {})[0] == 404


@pytest.mark.parametrize("body", [{}, {"holder": "api"}, {"pid": 1}])
def test_acquire_without_a_holder_or_a_pid_is_400(control, body):
    base, *_ = control
    assert _call(base, "/supervisor/resources/acquire", body)[0] == 400


def test_acquire_grants_with_200_and_answers_409_when_nothing_is_free(control):
    base, *_ = control
    first = _call(base, "/supervisor/resources/acquire", {"holder": "api", "pid": 1})
    assert first[0] == 200 and first[1]["granted"] is True and first[1]["request_id"]
    second = _call(base, "/supervisor/resources/acquire", {"holder": "api", "pid": 1})
    assert second == (409, {"granted": False, "resource": None, "request_id": None})


def test_release_frees_the_slot_and_needs_both_fields(control):
    base, *_ = control
    _, granted = _call(base, "/supervisor/resources/acquire", {"holder": "api", "pid": 1})
    assert _call(base, "/supervisor/resources/release", {"resource": granted["resource"]})[0] == 400
    assert _call(base, "/supervisor/resources/release", granted | {})[0] == 200
    assert _call(base, "/supervisor/resources/acquire", {"holder": "api", "pid": 1})[0] == 200


def test_reload_rereads_the_pools_from_the_configuration(control, tmp_path, monkeypatch):
    base, _, resources = control
    config = tmp_path / "c.toml"
    config.write_text('[[compute_pools]]\nname = "gpu"\nmax_concurrent = 4\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    status, body = _call(base, "/supervisor/resources/reload", {})
    assert status == 200 and body == {"status": "reloaded", "pools": ["gpu"]}
    assert resources.status()["gpu"]["capacity"] == 4


def test_restart_of_an_unknown_worker_is_404(control):
    assert _call(control[0], "/supervisor/restart/ghost", {})[0] == 404


def test_restart_restarts_releases_leases_and_clears_the_give_up_state(control):
    base, sup, resources = control
    sup._given_up.add("api")
    sup._fast_deaths["api"], sup._backoff["api"] = 3, 16.0
    resources.acquire("api", 99)
    status, body = _call(base, "/supervisor/restart/api", {})
    assert (status, body) == (200, {"status": "restarted", "worker": "api"})
    assert sup.workers["api"].restarted == 1
    assert "api" not in sup._given_up and sup._fast_deaths["api"] == 0 and sup._backoff["api"] == 1.0
    assert resources.acquire("other", 1)[0] == "gpu"      # the dead holder's slot was given back


# ── starting and stopping workers ────────────────────────────────────────────

def test_main_starts_the_four_workers_with_their_hosts_ports_and_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "_resolve_vault_root", lambda: tmp_path)
    monkeypatch.setattr(supervisor, "_venv_bin", lambda name: f"/venv/bin/{name}")
    monkeypatch.setattr(supervisor, "_configure_logging", lambda: None)
    monkeypatch.setattr(supervisor, "_check_pool_vram_fit", lambda *a, **k: [])
    monkeypatch.setattr(supervisor, "_profile_missing_models", lambda *a, **k: None)
    built = {}

    class _Recorder:
        def __init__(self, workers, resources):
            built["workers"] = workers
        def start_all(self): built["started"] = True
        def monitor_loop(self): built["monitored"] = True
        def stop_all(self): built["stopped"] = True

    with patch.object(supervisor, "Supervisor", _Recorder), patch.object(supervisor, "ThreadingHTTPServer") as http, \
         patch.object(supervisor.signal, "signal"):
        supervisor.main(host="0.0.0.0", api_port=1, web_port=2, chroma_port=3, kg_port=4, supervisor_port=5, reload=True)

    w = built["workers"]
    assert set(w) == {"api", "web", "chroma", "kg"}
    assert w["api"].cmd[:6] == ["/venv/bin/uvicorn", "prismarium.server.app:app", "--host", "0.0.0.0", "--port", "1"]
    assert "--reload" in w["api"].cmd
    assert w["api"]._env["PRISMARIUM_SUPERVISOR_PORT"] == "5" and w["api"]._env["PRISMARIUM_KG_PORT"] == "4"
    assert "--proxy-headers" in w["api"].cmd and "--proxy-headers" in w["web"].cmd
    assert "--reload" not in w["web"].cmd and w["web"].cmd[5] == "2"
    assert w["chroma"].cmd[w["chroma"].cmd.index("--host") + 1] == "127.0.0.1"
    assert w["chroma"].cmd[w["chroma"].cmd.index("--port") + 1] == "3"
    assert w["chroma"].cmd[w["chroma"].cmd.index("--path") + 1] == str(tmp_path / ".vault-files" / "chromadb")
    assert (tmp_path / ".vault-files" / "chromadb").is_dir()
    assert w["kg"].cmd[:6] == ["/venv/bin/uvicorn", "prismarium.server.kg_app:app", "--host", "0.0.0.0", "--port", "4"]
    assert w["kg"]._env["PRISMARIUM_SUPERVISOR_PORT"] == "5"
    assert [w[n]._stop_timeout for n in ("api", "web", "chroma", "kg")] == [10.0, 5.0, 5.0, 15.0]
    assert http.call_args.args[0] == ("127.0.0.1", 5)       # the control API is always loopback
    assert built["started"] and built["monitored"] and built["stopped"]


def test_a_worker_starts_in_its_own_session_and_dies_with_its_parent():
    with patch.object(supervisor.subprocess, "Popen") as popen:
        popen.return_value = _Proc()
        w = Worker("api", ["x"])
        w.start()
    kwargs = popen.call_args.kwargs
    assert kwargs["start_new_session"] is True and kwargs["preexec_fn"] is supervisor._die_with_parent


def test_stopping_a_worker_terminates_it_and_kills_it_only_after_the_timeout():
    w = Worker("api", ["x"], stop_timeout=7.0)
    w.proc = _Proc()
    w.stop()
    assert w.proc.terminated and not w.proc.killed and w.proc.wait_timeouts == [7.0]

    stubborn = Worker("api", ["x"], stop_timeout=7.0)
    stubborn.proc = _Proc()
    stubborn.proc._wait_raises = True
    stubborn.stop()
    assert stubborn.proc.terminated and stubborn.proc.killed


def test_stopping_a_worker_that_is_not_running_does_nothing():
    w = Worker("api", ["x"])
    w.stop()                         # never started
    w.proc = _Proc(alive=False)
    w.stop()
    assert not w.proc.terminated


# ── crash backoff ────────────────────────────────────────────────────────────

def test_the_restart_delay_doubles_after_each_restart_up_to_30_seconds(monkeypatch):
    monkeypatch.setattr(Supervisor, "_POLL_INTERVAL", 0.123)     # so a poll wait cannot be mistaken for a delay

    class _Event:
        def __init__(self):
            self.flag, self.delays = False, []
        def is_set(self): return self.flag
        def set(self): self.flag = True
        def wait(self, timeout=None):
            if timeout is not None and timeout != Supervisor._POLL_INTERVAL:
                self.delays.append(timeout)
                if len(self.delays) >= 8:
                    self.flag = True
            return self.flag

    class _Dead:
        def __init__(self):
            self._restart_lock = threading.Lock()
        def is_alive(self): return False
        def uptime(self): return 60.0           # a slow death, so the crash loop never gives up
        def _do_restart(self): pass

    sup = Supervisor({"api": _Dead()}, MagicMock())
    sup._stop_event = _Event()
    sup.monitor_loop()
    assert sup._stop_event.delays[:7] == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0]


def test_a_crash_restart_releases_the_dead_workers_leases(monkeypatch):
    monkeypatch.setattr(Supervisor, "_POLL_INTERVAL", 0.123)
    resources = MagicMock()

    class _Once:
        def __init__(self):
            self.flag = False
        def is_set(self): return self.flag
        def set(self): self.flag = True
        def wait(self, timeout=None):
            if timeout is not None and timeout != Supervisor._POLL_INTERVAL:
                return False
            self.flag = True
            return True

    class _Dead:
        _restart_lock = threading.Lock()
        def is_alive(self): return False
        def uptime(self): return 60.0
        def _do_restart(self): pass

    sup = Supervisor({"api": _Dead()}, resources)
    sup._stop_event = _Once()
    sup.monitor_loop()
    resources.release_all_held_by.assert_called_with("api")


# ── a pool's limit changing while leases are held ────────────────────────────

def test_lowering_a_pools_limit_keeps_the_leases_and_blocks_new_ones_until_they_drain():
    rm = ResourceManager({"gpu": 3})
    ids = [rm.acquire("api", 1)[1] for _ in range(3)]
    rm.reload_config({"gpu": 1})
    assert rm.status()["gpu"]["capacity"] == 1 and len(rm._leases["gpu"]) == 3     # nothing was evicted
    assert rm.acquire("api", 1) == (None, None)
    rm.release("gpu", ids[0]); rm.release("gpu", ids[1])
    assert rm.acquire("api", 1) == (None, None)                                    # one lease left, limit one
    rm.release("gpu", ids[2])
    assert rm.acquire("api", 1)[0] == "gpu"


def test_a_pool_removed_from_the_configuration_keeps_its_leases_but_takes_no_new_ones():
    rm = ResourceManager({"old": 2, "keep": 1})
    lease = rm.acquire("api", 1, pool="old")
    rm.reload_config({"keep": 1})
    assert rm.acquire("api", 1, pool="old") == (None, None)
    assert rm.acquire("api", 1)[0] == "keep"
    rm.release("old", lease[1])
    assert rm._leases["old"] == {}


def test_status_reports_a_removed_pool_as_draining_while_it_still_holds_leases():
    rm = ResourceManager({"old": 2, "keep": 1})
    lease = rm.acquire("api", 1, pool="old")
    rm.reload_config({"keep": 1})
    status = rm.status()
    assert status["old"]["draining"] is True and status["old"]["capacity"] == 0 and status["old"]["in_use"] == 1
    assert status["keep"]["draining"] is False
    rm.release("old", lease[1])
    assert set(rm.status()) == {"keep"}


def test_status_leaves_out_a_removed_pool_that_holds_nothing():
    rm = ResourceManager({"old": 1, "keep": 1})
    rm.reload_config({"keep": 1})
    assert set(rm.status()) == {"keep"}


def test_the_status_route_answers_after_a_reload_removed_a_pool_that_still_holds_a_lease(control, tmp_path, monkeypatch):
    base, _, resources = control
    held = resources.acquire("api", 1)
    assert held[0] is not None
    config = tmp_path / "c.toml"
    config.write_text('[[compute_pools]]\nname = "other"\nmax_concurrent = 2\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    assert _call(base, "/supervisor/resources/reload", {})[0] == 200
    status, body = _call(base, "/supervisor/status")
    assert status == 200
    draining = [name for name, pool in body["resources"].items() if pool["draining"]]
    assert draining == [held[0]] and body["resources"]["other"]["draining"] is False


@pytest.mark.parametrize("text, message", [
    ('[[compute_pools]]\nmax_concurrent = 4\n', "name"),                                   # no name
    ('[[compute_pools]]\nname = "a"\n[[compute_pools]]\nname = "a"\n', "unique"),
    ('[[compute_pools]]\nname = "a"\nmax_concurrent = 0\n', "at least 1"),
    ('[[compute_pools]]\nname = "a"\nmax_concurrent = "many"\n', "many"),
    ('[[compute_pools]]\nname = "a"\n[[compute_pools.models]]\nvram_mb = 5\n', "name"),     # a model with no name
])
def test_a_malformed_compute_pools_section_is_refused(tmp_path, monkeypatch, text, message):
    config = tmp_path / "c.toml"
    config.write_text(text)
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    with pytest.raises(ValueError, match="compute_pools") as err:
        supervisor._load_compute_pools()
    assert message in str(err.value)


def test_a_config_file_that_is_not_toml_is_refused_by_the_supervisor_reader(tmp_path, monkeypatch):
    config = tmp_path / "c.toml"
    config.write_text("not = = toml")
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    with pytest.raises(ValueError, match="c.toml"):
        supervisor._read_raw_config()


def test_the_supervisor_does_not_start_with_a_malformed_pool_section(tmp_path, monkeypatch):
    config = tmp_path / "c.toml"
    config.write_text('[[compute_pools]]\nmax_concurrent = 4\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    monkeypatch.setattr(supervisor, "_configure_logging", lambda: None)
    with patch.object(supervisor, "Supervisor") as built, pytest.raises(SystemExit) as stop:
        supervisor.main()
    assert "compute_pools" in str(stop.value) and not built.called


def test_reload_with_a_malformed_pool_section_answers_422_and_keeps_the_pools(control, tmp_path, monkeypatch):
    base, _, resources = control
    before = resources.status()
    config = tmp_path / "c.toml"
    config.write_text('[[compute_pools]]\nmax_concurrent = 4\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    status, body = _call(base, "/supervisor/resources/reload", {})
    assert status == 422 and body["invalid"] is True and "compute_pools" in body["error"]
    assert resources.status() == before
