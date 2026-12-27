"""GNOME/KDE Wayland capture: xdg-desktop-portal ScreenCast + PipeWire (GStreamer)."""
import os
import secrets
import time

from PIL import Image

from . import config

BUS = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"


class Cast:
    def __init__(self):
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gio, GLib, Gst
        Gst.init(None)
        self.Gio, self.GLib, self.Gst = Gio, GLib, Gst
        self.context = GLib.MainContext()  # private: portal signals arrive here
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.session = self.pipeline = self.fd = self.image = None
        self.closed = self.broken = self.was_locked = False
        self.stopped = ""  # set when the user said no: never ask again this run
        for name in ("org.gnome.ScreenSaver", "org.freedesktop.ScreenSaver"):
            self._subscribe(name, "ActiveChanged", None, self._on_lock, name)

    def _call(self, path, iface, method, args=None, name=BUS):
        return self.bus.call_sync(name, path, iface, method, args, None,
                                  self.Gio.DBusCallFlags.NONE, 10000, None)

    def _subscribe(self, iface, signal, path, callback, sender=BUS):
        # GDBus delivers to the thread-default context at the time of subscribing.
        self.context.push_thread_default()
        try:
            return self.bus.signal_subscribe(sender, iface, signal, path, None,
                                             self.Gio.DBusSignalFlags.NONE, callback)
        finally:
            self.context.pop_thread_default()

    def _request(self, method, signature, args, options):
        """Call a portal method and wait for its Response signal."""
        token = "rewind_" + secrets.token_hex(8)
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        path = f"{PATH}/request/{sender}/{token}"
        reply = []

        def listen(where):
            return self._subscribe("org.freedesktop.portal.Request", "Response", where,
                                   lambda *a: reply.append(a[5].unpack()))

        sub = listen(path)  # before the call, so a fast reply is not missed
        try:
            options["handle_token"] = self.GLib.Variant("s", token)
            handle = self._call(PATH, CAST, method,
                                self.GLib.Variant(signature, (*args, options))).unpack()[0]
            if handle != path:  # portals older than 0.9 choose their own path
                self.bus.signal_unsubscribe(sub)
                path, sub = handle, listen(handle)
            deadline = time.monotonic() + 120  # the user may be reading a dialog
            while not reply and time.monotonic() < deadline:
                if not self.context.iteration(False):
                    time.sleep(0.05)
        finally:
            self.bus.signal_unsubscribe(sub)
        if not reply:
            try:
                self._call(path, "org.freedesktop.portal.Request", "Close")
            except self.GLib.Error:
                pass  # the request is already gone
        if not reply or reply[0][0] != 0:
            # 1 is the user's "no"; anything else during a screen lock is not.
            if not (reply and reply[0][0] != 1 and self._locked()):
                self.stopped = ("Screen sharing was not allowed. "
                                "Restart Rewind to be asked again.")
            raise RuntimeError(self.stopped or "Screen is locked.")
        return reply[0][1]

    def _locked(self):
        for name in ("org.gnome.ScreenSaver", "org.freedesktop.ScreenSaver"):
            try:
                path = "/" + name.replace(".", "/")
                return self._call(path, name, "GetActive", name=name).unpack()[0]
            except self.GLib.Error:
                pass
        return False

    def _open(self):
        V = self.GLib.Variant
        self.was_locked = False
        made = self._request("CreateSession", "(a{sv})", (),
                             {"session_handle_token": V("s", "rewind_" + secrets.token_hex(8))})
        self.session = made["session_handle"]
        self._subscribe_id = self._subscribe("org.freedesktop.portal.Session", "Closed",
                                             self.session, self._on_closed)
        saved = config.data_dir() / "portal_token"
        options = {"types": V("u", 1), "persist_mode": V("u", 2)}  # monitor, until revoked
        if saved.exists():
            options["restore_token"] = V("s", saved.read_text().strip())
        self._request("SelectSources", "(oa{sv})", (self.session,), options)
        result = self._request("Start", "(osa{sv})", (self.session, ""), {})

        # Tokens are single-use: always replace the old one.
        saved.unlink(missing_ok=True)
        if result.get("restore_token"):
            saved.parent.mkdir(parents=True, exist_ok=True)
            with os.fdopen(os.open(saved, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
                f.write(result["restore_token"])

        reply, fds = self.bus.call_with_unix_fd_list_sync(
            BUS, PATH, CAST, "OpenPipeWireRemote", V("(oa{sv})", (self.session, {})),
            None, self.Gio.DBusCallFlags.NONE, 10000, None, None)
        self.fd = fds.get(reply.unpack()[0])
        node, props = result["streams"][0]
        serial = props.get("pipewire-serial")
        target = f"target-object={serial}" if serial is not None else f"path={node}"
        self.pipeline = self.Gst.parse_launch(
            f"pipewiresrc fd={self.fd} {target} always-copy=true ! videoconvert ! "
            "video/x-raw,format={BGRx,BGRA,RGBx,RGBA} ! "
            "appsink name=sink max-buffers=1 drop=true sync=false")
        state = self.pipeline.set_state(self.Gst.State.PLAYING)
        if state == self.Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start the PipeWire stream.")

    def _on_closed(self, *_):
        self.closed = True

    def _on_lock(self, *a):
        if a[5].unpack()[0]:
            self.was_locked = True

    def close(self):
        if self.pipeline:
            self.pipeline.set_state(self.Gst.State.NULL)
        if self.fd is not None:
            os.close(self.fd)
        if self.session:
            self.bus.signal_unsubscribe(self._subscribe_id)
            try:
                self._call(self.session, "org.freedesktop.portal.Session", "Close")
            except self.GLib.Error:
                pass  # already closed
        self.session = self.pipeline = self.fd = self.image = None
        self.closed = self.broken = False

    def grab(self):
        while self.context.iteration(False):
            pass
        if self.closed:
            # GNOME closes sessions on screen lock; otherwise the user pressed stop.
            # The lock may be over by now if recording paused while idle.
            if not (self.was_locked or self._locked()):
                self.stopped = "Screen sharing was stopped. Restart Rewind to resume."
            self.close()
        elif self.broken:
            self.close()
        if self.stopped:
            raise RuntimeError(self.stopped)
        if not self.pipeline:
            if self._locked():
                raise RuntimeError("Screen is locked.")
            try:
                self._open()
            except Exception:
                self.close()
                raise
        error = self.pipeline.get_bus().pop_filtered(
            self.Gst.MessageType.ERROR | self.Gst.MessageType.EOS)
        if error:
            self.broken = True  # reconnect next time, after any Closed signal arrives
            raise RuntimeError("PipeWire stream ended.")
        wait = 0 if self.image else 5 * self.Gst.SECOND
        sample = self.pipeline.get_by_name("sink").emit("try-pull-sample", wait)
        if sample:
            self.image = self._to_image(sample)
        if not self.image:
            raise RuntimeError("No frame from PipeWire yet.")
        return self.image  # no new sample means the screen has not changed

    def _to_image(self, sample):
        info = sample.get_caps().get_structure(0)
        size = info.get_value("width"), info.get_value("height")
        buffer = sample.get_buffer()
        ok, mapped = buffer.map(self.Gst.MapFlags.READ)
        if not ok:
            raise RuntimeError("Could not read the PipeWire frame.")
        try:
            data = bytes(mapped.data)
        finally:
            buffer.unmap(mapped)
        mode = "BGRX" if info.get_value("format").startswith("BGR") else "RGBX"
        # Rows may be padded, so take the stride from the buffer length.
        return Image.frombytes("RGB", size, data, "raw", mode, len(data) // size[1])


_cast = None


def grab() -> Image.Image:
    global _cast
    if _cast is None:
        _cast = Cast()
    return _cast.grab()
