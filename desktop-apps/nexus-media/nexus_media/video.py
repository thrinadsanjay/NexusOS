"""``MpvVideo``: a Qt Quick item that shows libmpv's video through mpv's OpenGL render API.

The window must use Qt Quick's OpenGL backend (``app.prepare_graphics`` sets it) and the
basic render loop: mpv's update callback and render calls both need Python's GIL, and with
the threaded loop a GUI-thread call that waits for the render thread could deadlock.
"""

from __future__ import annotations

from PySide6.QtCore import Property, Qt, Signal
from PySide6.QtGui import QOpenGLContext
from PySide6.QtOpenGL import QOpenGLFramebufferObject
from PySide6.QtQuick import QQuickFramebufferObject

_player = None  # set by app.main(); QML creates the item, so it finds the engine here


def set_player(player) -> None:
    global _player
    _player = player


def _get_proc_address(_ctx, name):
    ctx = QOpenGLContext.currentContext()
    if ctx is None:
        return 0
    addr = ctx.getProcAddress(name)
    return int(addr) if addr else 0


_GPA = None


def _gpa():
    global _GPA
    if _GPA is None:
        import mpv

        _GPA = mpv.MpvGlGetProcAddressFn(_get_proc_address)
    return _GPA


class _Renderer(QQuickFramebufferObject.Renderer):
    def __init__(self, item: MpvVideo) -> None:
        super().__init__()
        self.item = item
        self.ctx = None
        self.fbo = None

    def createFramebufferObject(self, size):
        from shiboken6 import Shiboken

        if self.ctx is None and _player is not None and _player.mpv is not None:
            import mpv

            self.ctx = mpv.MpvRenderContext(_player.mpv, "opengl", opengl_init_params={"get_proc_address": _gpa()})
            self.ctx.update_cb = self.item.frameReady.emit
            self.item.contextReady.emit()
        if self.fbo is not None:
            Shiboken.invalidate(self.fbo)  # Qt deleted the previous one before asking for a new size
        self.fbo = QOpenGLFramebufferObject(size)
        return self.fbo

    def render(self) -> None:
        if self.ctx is None:
            return
        fbo = self.framebufferObject()
        self.ctx.render(flip_y=False, opengl_fbo={"w": fbo.width(), "h": fbo.height(), "fbo": fbo.handle()})

    def free(self) -> None:
        if self.ctx is not None:
            self.ctx.free()
            self.ctx = None


class MpvVideo(QQuickFramebufferObject):
    frameReady = Signal()
    contextReady = Signal()
    activeChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._renderer: _Renderer | None = None
        self._active = False
        self.frameReady.connect(self.update, Qt.QueuedConnection)
        self.contextReady.connect(self._on_context, Qt.QueuedConnection)

    def createRenderer(self):
        self._renderer = _Renderer(self)
        win = self.window()
        if win is not None:
            win.sceneGraphInvalidated.connect(self._renderer.free, Qt.DirectConnection)
        return self._renderer

    def _on_context(self) -> None:
        self._active = True
        self.activeChanged.emit()
        if _player is not None:
            _player.setVideoReady(True)

    def release(self) -> None:
        """Free mpv's render context while the OpenGL context still exists (window teardown)."""
        if self._renderer is not None:
            self._renderer.free()

    active = Property(bool, lambda s: s._active, notify=activeChanged)
