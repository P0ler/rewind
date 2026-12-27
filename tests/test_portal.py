"""portal.py against a fake gi: no D-Bus, PipeWire or screen is touched."""
import os
import sys
from types import SimpleNamespace as NS

import pytest

from rewind import portal


class Variant:
    def __init__(self, signature, value):
        self.signature, self.value = signature, value

    def unpack(self):
        def plain(v):
            if isinstance(v, Variant):
                return plain(v.value)
            if isinstance(v, dict):
                return {k: plain(x) for k, x in v.items()}
            if isinstance(v, (tuple, list)):
                return type(v)(plain(x) for x in v)
            return v
        return plain(self.value)


class GLibError(Exception):
    pass


class Context:
    stack = []

    def __init__(self):
        self.queue = []

    def push_thread_default(self):
        self.stack.append(self)

    def pop_thread_default(self):
        assert self.stack.pop() is self

    def iteration(self, block):
        if not self.queue:
            return False
        self.queue.pop(0)()
        return True


class Bus:
    """A portal that answers like the spec; signals reach the subscriber's context."""

    def __init__(self):
        self.subs, self.calls, self.next = {}, [], 0
        self.locked = False
        self.codes = {}  # method -> response code
        self.old_paths = False
        self.stream = {"pipewire-serial": 77}
        self.tokens = iter(["first", "second", "third"])
        self.fds = []

    def get_unique_name(self):
        return ":1.42"

    def signal_subscribe(self, sender, iface, signal, path, arg0, flags, callback):
        self.next += 1
        context = Context.stack[-1] if Context.stack else None
        self.subs[self.next] = (iface, signal, path, callback, context)
        return self.next

    def signal_unsubscribe(self, sub):
        del self.subs[sub]

    def emit(self, iface, signal, path, value):
        for i, s, p, callback, context in list(self.subs.values()):
            if (i, s) == (iface, signal) and p in (None, path) and context:
                context.queue.append(
                    lambda c=callback: c(self, "x", path, iface, signal, Variant("", value)))

    def call_sync(self, name, path, iface, method, args, reply, flags, timeout, cancel):
        self.calls.append((method, path, args.unpack() if args else None))
        if method == "GetActive":
            return Variant("(b)", (self.locked,))
        if method == "Close":
            return Variant("()", ())
        options = args.unpack()[-1]
        handle = f"{portal.PATH}/request/1_42/{options['handle_token']}"
        if self.old_paths:
            handle += "_old"
        result = {
            "CreateSession": {"session_handle": "/session/s"},
            "SelectSources": {},
            "Start": {"streams": [(5, self.stream)], "restore_token": next(self.tokens)}
            if method == "Start" else {},
        }[method]
        # Emitted after the caller has had a chance to resubscribe.
        code = self.codes.get(method, 0)
        if code is not None:
            self.pending = (handle, (code, result))
            if not self.old_paths:
                self.flush()
        return Variant("(o)", (handle,))

    def flush(self):
        if self.pending:
            self.emit("org.freedesktop.portal.Request", "Response", *self.pending)
            self.pending = None

    def call_with_unix_fd_list_sync(self, *args):
        assert args[3] == "OpenPipeWireRemote" and len(args) == 10
        fd = os.open(os.devnull, os.O_RDONLY)
        self.fds.append(fd)
        return Variant("(h)", (0,)), NS(get=lambda i: fd)


class Sample:
    def __init__(self, data, size, fmt="BGRx"):
        info = {"width": size[0], "height": size[1], "format": fmt}
        self.caps = NS(get_structure=lambda i: NS(get_value=info.get))
        self.buffer = NS(map=lambda flags: (True, NS(data=data)), unmap=lambda m: None)

    def get_caps(self):
        return self.caps

    def get_buffer(self):
        return self.buffer


class Pipeline:
    def __init__(self, gst, text):
        self.gst, self.text, self.states = gst, text, []

    def set_state(self, state):
        self.states.append(state)
        return self.gst.state_result

    def get_bus(self):
        return NS(pop_filtered=lambda mask: self.gst.error)

    def get_by_name(self, name):
        return NS(emit=lambda signal, wait: self.gst.samples.pop(0) if self.gst.samples else None)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("REWIND_HOME", str(tmp_path))
    bus = Bus()
    gst = NS(SECOND=10 ** 9, State=NS(PLAYING="play", NULL="null"),
             StateChangeReturn=NS(FAILURE="fail"), MessageType=NS(ERROR=1, EOS=2),
             MapFlags=NS(READ=1), init=lambda a: None, state_result="ok", error=None,
             samples=[Sample(bytes([3, 2, 1, 0] * 2), (2, 1))], pipelines=[])
    gst.parse_launch = lambda text: gst.pipelines.append(Pipeline(gst, text)) or gst.pipelines[-1]
    gio = NS(BusType=NS(SESSION=1), DBusCallFlags=NS(NONE=0), DBusSignalFlags=NS(NONE=0),
             bus_get_sync=lambda kind, cancel: bus)
    glib = NS(Variant=Variant, Error=GLibError, MainContext=Context)
    repository = NS(Gio=gio, GLib=glib, Gst=gst)
    monkeypatch.setitem(sys.modules, "gi", NS(require_version=lambda *a: None,
                                              repository=repository))
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    # Old portals: deliver the reply only once the caller iterates.
    real = Context.iteration

    def iteration(context, block):
        if bus.old_paths and getattr(bus, "pending", None):
            bus.flush()
        return real(context, block)

    monkeypatch.setattr(Context, "iteration", iteration)
    return NS(bus=bus, gst=gst, cast=portal.Cast(), home=tmp_path)


def args_of(env, method):
    return [c[2] for c in env.bus.calls if c[0] == method]


def test_opens_stream_and_reads_frame(env):
    image = env.cast.grab()
    assert image.getpixel((0, 0)) == (1, 2, 3)
    assert args_of(env, "SelectSources")[0][1]["types"] == 1
    assert args_of(env, "SelectSources")[0][1]["persist_mode"] == 2
    assert "restore_token" not in args_of(env, "SelectSources")[0][1]
    assert "target-object=77 " in env.gst.pipelines[0].text
    assert (env.home / "portal_token").read_text() == "first"
    assert env.cast.grab() is image  # unchanged screen
    assert not Context.stack


def test_node_id_without_serial_and_padded_rows(env):
    env.bus.stream = {}
    env.gst.samples = [Sample(bytes([9, 8, 7, 0, 0, 0, 0, 0] * 2), (1, 2), "RGBx")]
    assert env.cast.grab().getpixel((0, 1)) == (9, 8, 7)
    assert " path=5 " in env.gst.pipelines[0].text


def test_request_path_chosen_by_old_portal(env):
    env.bus.old_paths = True
    assert env.cast.grab()


@pytest.mark.parametrize("code", [1, 2])
def test_refusal_is_not_asked_again(env, code):
    env.bus.codes["Start"] = code
    for _ in range(2):
        with pytest.raises(RuntimeError, match="not allowed"):
            env.cast.grab()
    assert len(args_of(env, "Start")) == 1
    assert env.cast.session is None


def test_timeout_closes_request(env, monkeypatch):
    env.bus.codes["Start"] = None
    clock = iter(range(0, 10000, 50))
    monkeypatch.setattr(portal.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(portal.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="not allowed"):
        env.cast.grab()
    assert any(c[0] == "Close" and "/request/" in c[1] for c in env.bus.calls)


@pytest.mark.parametrize("still_locked", [True, False])
def test_lock_reconnects_with_new_token(env, still_locked):
    env.cast.grab()
    env.bus.emit("org.gnome.ScreenSaver", "ActiveChanged", "/org/gnome/ScreenSaver", (True,))
    env.bus.emit("org.freedesktop.portal.Session", "Closed", "/session/s", ({},))
    env.bus.locked = still_locked
    if still_locked:
        with pytest.raises(RuntimeError, match="locked"):
            env.cast.grab()
        env.bus.locked = False
    env.gst.samples = [Sample(bytes(4), (1, 1))]
    assert env.cast.grab()
    assert args_of(env, "SelectSources")[-1][1]["restore_token"] == "first"
    assert (env.home / "portal_token").read_text() == "second"


def test_user_stop_is_final_and_cleans_up(env):
    env.cast.grab()
    env.bus.emit("org.freedesktop.portal.Session", "Closed", "/session/s", ({},))
    with pytest.raises(RuntimeError, match="stopped"):
        env.cast.grab()
    assert env.gst.pipelines[0].states == ["play", "null"]
    with pytest.raises(OSError):
        os.fstat(env.bus.fds[0])
    assert len(env.bus.subs) == 2  # only the lock watchers remain


def test_stream_error_reconnects(env):
    env.cast.grab()
    env.gst.error = "boom"
    with pytest.raises(RuntimeError, match="ended"):
        env.cast.grab()
    env.gst.error = None
    env.gst.samples = [Sample(bytes(4), (1, 1))]
    assert env.cast.grab().size == (1, 1)
    assert len(env.gst.pipelines) == 2


def test_pipeline_start_failure(env):
    env.gst.state_result = "fail"
    with pytest.raises(RuntimeError, match="Could not start"):
        env.cast.grab()
    assert env.cast.pipeline is None and env.cast.session is None
