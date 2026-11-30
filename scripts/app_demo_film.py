"""Editor window, frame compositor and click-through script for scripts/record_app_demo.py."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import shiboken6
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPolygonF, QTextCursor, QTextDocument)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QListWidget, QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget)

MONO = "Menlo"
PROMPT = "student-analytics % "


class Editor(QWidget):
    """A plain code editor with a file list and a terminal panel, showing the sample project."""

    def __init__(self, files, traceback):
        super().__init__()
        self.files, self.traceback = files, traceback
        self.resize(1010, 650)
        self.setStyleSheet(
            "QWidget{background:#ffffff;color:#1f2328;}"
            "QListWidget{background:#f3f4f6;border:none;border-right:1px solid #d8dadf;font-size:14px;padding-top:6px;}"
            "QListWidget::item{padding:5px 12px;}"
            "QListWidget::item:selected{background:#dbe7fb;color:#1f2328;}"
            "QLabel#tab{background:#ffffff;border-bottom:2px solid #2f6feb;padding:7px 14px;font-size:13px;}"
            "QLabel#bar{background:#f3f4f6;border-bottom:1px solid #d8dadf;}"
            "QLabel#termhead{background:#24262b;color:#c9cdd4;font-size:11px;font-weight:600;padding:6px 12px;}"
            "QPlainTextEdit{border:none;}")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.tree = QListWidget()
        self.tree.setFixedWidth(190)
        self.tree.addItem("STUDENTANALYTICS")
        self.tree.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        for name in files:
            self.tree.addItem("   " + name)
        root.addWidget(self.tree)
        right = QVBoxLayout()
        right.setSpacing(0)
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        self.tab = QLabel()
        self.tab.setObjectName("tab")
        tabs.addWidget(self.tab)
        bar = QLabel()
        bar.setObjectName("bar")
        tabs.addWidget(bar, 1)
        right.addLayout(tabs)
        code_row = QHBoxLayout()
        code_row.setSpacing(0)
        font = QFont(MONO, 15)
        self.gutter = QPlainTextEdit()
        self.code = QPlainTextEdit()
        for box, color in ((self.gutter, "#8c959f"), (self.code, "#1f2328")):
            box.setReadOnly(True)
            box.setFont(font)
            box.setFrameShape(QPlainTextEdit.Shape.NoFrame)
            box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            box.setStyleSheet(f"QPlainTextEdit{{color:{color};padding-top:8px;}}")
        self.gutter.setFixedWidth(46)
        code_row.addWidget(self.gutter)
        code_row.addWidget(self.code, 1)
        right.addLayout(code_row, 3)
        head = QLabel("TERMINAL")
        head.setObjectName("termhead")
        right.addWidget(head)
        self.terminal = QPlainTextEdit()
        self.terminal.setReadOnly(True)
        self.terminal.setFont(QFont(MONO, 14))
        self.terminal.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.terminal.setStyleSheet("QPlainTextEdit{background:#1e1f24;color:#e4e4e4;padding:8px;}")
        right.addWidget(self.terminal, 2)
        root.addLayout(right, 1)
        self.set_terminal(PROMPT)
        self.open("config.py")

    def open(self, name):
        text = self.files[name].rstrip("\n")
        self.tab.setText(name)
        self.code.setPlainText(text)
        self.gutter.setPlainText("\n".join(f"{i:>3}" for i in range(1, text.count("\n") + 2)))
        self.setWindowTitle(f"{name} — StudentAnalytics")
        for i in range(self.tree.count()):
            if self.tree.item(i).text().strip() == name:
                self.tree.setCurrentRow(i)

    def file_item(self, name):
        return next(self.tree.item(i) for i in range(self.tree.count()) if self.tree.item(i).text().strip() == name)

    def set_terminal(self, text):
        self.terminal.setPlainText(text)
        self.terminal.moveCursor(QTextCursor.MoveOperation.End)


class Film:
    """Composite every visible window of this process onto one desktop image and write the video."""

    def __init__(self, screen, out, fps, fast, speedup=1):
        self.screen, self.out, self.fps, self.fast = screen, Path(out), fps, fast
        self.speedup = speedup          # playback speed of the whole video (model waits: fast)
        self.w, self.h = screen.width() // 2 * 2, screen.height() // 2 * 2
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.writer = cv2.VideoWriter(str(self.out), cv2.VideoWriter_fourcc(*"avc1"), fps, (self.w, self.h))
        self.order, self.seen = [], []
        self.caption, self.step, self.badge, self.card = None, None, None, None
        self.cursor, self.ripple_at, self.speed, self.tick_no, self.frames = QPointF(0, 0), 0.0, 1, 0, 0
        self.stills = {}
        self.zoom = None                # a widget shown enlarged so its text can be read

    def front(self, widget):
        if widget in self.order:
            self.order.remove(widget)
        self.order.append(widget)

    def windows(self):
        listed = [w for w in self.order if w.isVisible()]
        self.seen = [w for w in self.seen if shiboken6.isValid(w)]
        for w in QApplication.topLevelWidgets():
            if (w.isVisible() and isinstance(w, QDialog) and w not in self.seen):
                self.seen.append(w)
        dialogs = [w for w in self.seen if w.isVisible()]
        modal = QApplication.activeModalWidget()
        if modal in dialogs:
            dialogs.remove(modal)
            dialogs.append(modal)
        return listed + [w for w in dialogs if w not in listed]

    def compose(self):
        image = QImage(self.w, self.h, QImage.Format.Format_RGB32)
        p = QPainter(image)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        g = QLinearGradient(0, 0, self.w, self.h)
        g.setColorAt(0, QColor("#33476b"))
        g.setColorAt(1, QColor("#141a27"))
        p.fillRect(0, 0, self.w, self.h, g)
        if self.card:
            self._card(p)
        else:
            origin = self.screen.topLeft()
            for w in self.windows():
                self._window(p, w, w.geometry().translated(-origin))
            if self.zoom is not None:
                self._zoom(p, self.zoom)
            else:
                self._pointer(p, self.cursor - QPointF(origin))
            self._labels(p)
        p.end()
        return image

    def _window(self, p, w, r):
        frameless = bool(w.windowFlags() & Qt.WindowType.FramelessWindowHint)
        bar = 0 if frameless else 28
        outer = QRect(r.x(), r.y() - bar, r.width(), r.height() + bar)
        if not frameless:
            for k in range(1, 9):
                p.fillRect(outer.adjusted(-k, -k + 6, k, k + 6), QColor(0, 0, 0, 7))
            p.fillRect(QRect(outer.x(), outer.y(), outer.width(), bar), QColor("#2c2f36"))
            for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
                p.setBrush(QColor(c))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(outer.x() + 16 + 20 * i, outer.y() + 14), 6, 6)
            p.setPen(QColor("#e6e6e6"))
            p.setFont(QFont("Helvetica Neue", 12, QFont.Weight.DemiBold))
            p.drawText(QRect(outer.x(), outer.y(), outer.width(), bar), Qt.AlignmentFlag.AlignCenter, w.windowTitle())
        p.drawPixmap(r, w.grab())

    def _zoom(self, p, widget):
        """Dim the desktop and show one widget of the app enlarged, so its text can be read."""
        p.fillRect(0, 0, self.w, self.h, QColor(8, 12, 20, 200))
        lw, lh = widget.width(), widget.height()
        scale = min((self.w - 160) / lw, (self.h - 190) / lh, 2.2)
        tw, th = int(lw * scale), int(lh * scale)
        x, y = (self.w - tw) // 2, 70
        path = QPainterPath()
        path.addRoundedRect(QRectF(x - 18, y - 46, tw + 36, th + 64), 14, 14)
        p.fillPath(path, QColor("#101b29"))
        p.setPen(QColor("#99f6e4"))
        p.setFont(QFont("Helvetica Neue", 15, QFont.Weight.Bold))
        p.drawText(QRectF(x, y - 40, tw, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "ScreenSense assistant, zoomed in")
        p.drawPixmap(QRect(x, y, tw, th), widget.grab())

    def _pointer(self, p, at):
        age = time.monotonic() - self.ripple_at
        if age < 0.5:
            p.setPen(QPen(QColor(255, 210, 80, int(255 * (1 - age / 0.5))), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(at, 10 + 40 * age, 10 + 40 * age)
        x, y = at.x(), at.y()
        arrow = QPolygonF([QPointF(x, y), QPointF(x, y + 21), QPointF(x + 5, y + 16), QPointF(x + 9, y + 25),
                           QPointF(x + 12, y + 24), QPointF(x + 8, y + 15), QPointF(x + 15, y + 15)])
        p.setPen(QPen(QColor("black"), 1.4))
        p.setBrush(QColor("white"))
        p.drawPolygon(arrow)

    def _pill(self, p, text, center_x, top, size, bg, fg, bold=True):
        p.setFont(QFont("Helvetica Neue", size, QFont.Weight.Bold if bold else QFont.Weight.Normal))
        width = p.fontMetrics().horizontalAdvance(text) + 2 * size
        height = int(size * 2.3)
        rect = QRectF(center_x - width / 2, top, width, height)
        path = QPainterPath()
        path.addRoundedRect(rect, height / 2, height / 2)
        p.fillPath(path, bg)
        p.setPen(fg)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        return rect

    def _labels(self, p):
        if self.caption:
            text = (f"{self.step}  ·  {self.caption}" if self.step else self.caption)
            self._pill(p, text, self.w / 2, self.h - 64, 17, QColor(12, 16, 26, 225), QColor("white"))
        if self.badge:
            self._pill(p, self.badge, self.w - 190, 14, 13, QColor(230, 162, 27, 235), QColor("#1b1300"))

    def _card(self, p):
        title, lines = self.card[0], self.card[1:]
        p.setPen(QColor("white"))
        p.setFont(QFont("Helvetica Neue", 34, QFont.Weight.Bold))
        p.drawText(QRect(0, self.h // 2 - 120, self.w, 60), Qt.AlignmentFlag.AlignCenter, title)
        p.setFont(QFont("Helvetica Neue", 18))
        p.setPen(QColor("#d5ddea"))
        for i, line in enumerate(lines):
            p.drawText(QRect(0, self.h // 2 - 40 + 38 * i, self.w, 36), Qt.AlignmentFlag.AlignCenter, line)

    def tick(self):
        self.tick_no += 1
        step = self.speed if self.speed > 1 else self.speedup
        if self.tick_no % step:
            return
        image = self.compose().convertToFormat(QImage.Format.Format_RGB888)
        array = np.frombuffer(image.constBits(), np.uint8).reshape(self.h, image.bytesPerLine())
        frame = array[:, :self.w * 3].reshape(self.h, self.w, 3)[:, :, ::-1]
        self.writer.write(np.ascontiguousarray(frame))
        self.frames += 1
        return image

    def still(self, name):
        self.stills[name] = self.compose()

    def grab(self, name, widget):
        self.stills[name] = widget.grab().toImage()

    def close(self):
        self.writer.release()
        for name, image in self.stills.items():
            image.save(str(self.out.with_name(f"{self.out.stem}_{name}.png")))


class Director(QObject):
    """Clicks through the real app; every step waits long enough to be followed in the video."""

    finished = Signal(int)

    def __init__(self, qapp, film, dash, editor, with_ai=True):
        super().__init__()
        self.qapp, self.film, self.dash, self.editor, self.with_ai = qapp, film, dash, editor, with_ai
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.wait_until, self.wait_for, self.deadline = 0.0, None, 0.0
        self.move_from = self.move_to = None
        self.move_start = self.move_end = 0.0
        self.times, self.notes, self.busy = {}, [], False
        self.script = self.scenario()

    # ---- engine -------------------------------------------------------------------------
    def start(self):
        screen = self.film.screen
        self.dash.resize(1120, 740)
        self.dash.move(screen.x() + 24, screen.y() + 40)
        self.editor.move(screen.x() + screen.width() - 1010 - 24, screen.y() + screen.height() - 650 - 30)
        self.film.cursor = QPointF(screen.center())
        self.t0 = time.monotonic()
        self.dash.show()
        self.film.front(self.dash)
        self.timer.start(int(1000 / self.film.fps))

    def _tick(self):
        if self.busy:
            return
        self.busy = True
        try:
            now = time.monotonic()
            if self.move_to is not None:
                k = min(1.0, (now - self.move_start) / max(0.01, self.move_end - self.move_start))
                k = k * k * (3 - 2 * k)
                self.film.cursor = self.move_from + (self.move_to - self.move_from) * k
            self.film.tick()
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox) and modal.icon() in (QMessageBox.Icon.Warning,
                                                                   QMessageBox.Icon.Critical,
                                                                   QMessageBox.Icon.Information):
                raise RuntimeError(f"app showed a message: {modal.text()}")
            if now < self.wait_until:
                return
            if self.wait_for is not None:
                if not self.wait_for():
                    if now > self.deadline:
                        raise TimeoutError(self.wait_label)
                    return
                self.wait_for = None
            command = next(self.script)
            label = f"{self.film.step or '-'} {self.film.caption or (self.film.card or [''])[0]}"
            if label != getattr(self, "last_label", None):
                self.last_label = label
                print(f"[{time.monotonic() - self.t0:6.1f}s] {label}", flush=True)
            if callable(command):
                self.wait_for, self.wait_label = command, getattr(command, "__name__", "condition")
                self.deadline = now + 240
            else:
                self.wait_until = now + float(command)
        except StopIteration:
            self.timer.stop()
            self.finished.emit(0)
        except Exception as exc:                      # stop cleanly and keep what was filmed
            self.notes.append(f"stopped: {type(exc).__name__}: {exc}")
            self.timer.stop()
            self.finished.emit(1)
        finally:
            self.busy = False

    def report(self):
        lines = [f"video: {self.film.out} ({self.film.frames} frames, {self.film.frames / self.film.fps:.0f} s)"]
        lines += [f"{k}: {v:.1f} s" for k, v in self.times.items()] + self.notes
        return "\n".join(lines)

    # ---- helpers used by the scenario --------------------------------------------------------
    def move(self, target, seconds=0.7):
        if isinstance(target, QWidget):
            target = target.mapToGlobal(target.rect().center())
        self.move_from, self.move_to = QPointF(self.film.cursor), QPointF(target)
        self.move_start, self.move_end = time.monotonic(), time.monotonic() + seconds
        return seconds + 0.15

    def click(self, widget, action=None):
        yield self.move(widget)
        self.film.ripple_at = time.monotonic()
        QTimer.singleShot(0, action or widget.click)
        yield 0.6

    def pick(self, listing, item):
        point = listing.viewport().mapToGlobal(listing.visualItemRect(item).center())
        yield self.move(point)
        self.film.ripple_at = time.monotonic()
        listing.setCurrentItem(item)
        item.setSelected(True)
        yield 0.6

    @staticmethod
    def button(widget, text):
        for b in widget.findChildren(QAbstractButton):
            if text.lower() in b.text().replace("&", "").lower() and b.isVisible():
                return b
        raise LookupError(f"no button '{text}' in {widget.windowTitle()}")

    @staticmethod
    def modal_titled(key):
        """Wait for a dialog by title, or a message box by its text (macOS hides message box titles)."""
        def check():
            m = QApplication.activeModalWidget()
            if m is None or not m.isVisible():
                return False
            return m.windowTitle().startswith(key) or (isinstance(m, QMessageBox) and key in m.text())
        check.__name__ = f"dialog '{key}'"
        return check

    # ---- the run ------------------------------------------------------------------------------
    def scenario(self):
        film, dash, editor = self.film, self.dash, self.editor
        assistant = dash.floating_assistant
        film.card = ["ScreenSense: a real run of our app",
                     "8 GB MacBook (Apple M2) · the app's own windows and dialogs",
                     "Step 1 on the laptop with our fine-tuned Qwen3-VL-2B · Step 2 with Claude"]
        yield 7.0
        film.card = None

        film.step, film.caption = "1", "Approve only the window ScreenSense may record"
        editor.show()
        film.front(editor)
        film.front(dash)
        dash.raise_()
        yield 1.2
        yield from self.click(dash.nav["Applications"])
        yield from self.click(self.button(dash.pages["Applications"].widget(), "Refresh Windows"))
        yield 0.6
        item = next(dash.available.item(i) for i in range(dash.available.count())
                    if dash.available.item(i).text().startswith("config.py"))
        yield from self.pick(dash.available, item)
        yield from self.click(self.button(dash.pages["Applications"].widget(), "Approve Selected"))
        yield 1.5

        film.step, film.caption = "2", "Start recording: one screenshot per second, kept on this computer"
        yield from self.click(dash.nav["Home"])
        yield from self.click(dash.start_record_button)
        yield self.modal_titled("Select windows")
        yield 0.8
        dialog = QApplication.activeModalWidget()
        listing = dialog.findChildren(QListWidget)[0]
        yield from self.pick(listing, listing.item(0))
        ok = dialog.findChildren(QDialogButtonBox)[0].button(QDialogButtonBox.StandardButton.Ok)
        yield from self.click(ok)
        yield self.modal_titled("Start recording these")
        yield 2.0
        yield from self.click(QApplication.activeModalWidget().button(QMessageBox.StandardButton.Yes))

        def recording():
            return any(job["state"] == "recording" for job in dash.window_jobs.values())
        yield recording
        yield 1.0
        film.grab("dashboard", dash)

        film.step, film.caption = "3", "Work as usual. A typo in config.py goes unnoticed"
        film.front(editor)
        editor.raise_()
        yield 5.0
        for name, seconds in (("main.py", 3.5), ("data_loader.py", 4.0), ("students.csv", 3.5), ("main.py", 2.0)):
            if name == "main.py" and "left config.py" not in self.times:
                self.times["left config.py"] = time.monotonic()
            yield from self.pick_file(name)
            yield seconds
        film.caption = "Run the program"
        for i in range(1, len("python main.py") + 1):
            editor.set_terminal(PROMPT + "python main.py"[:i])
            yield 0.08
        yield 0.5
        editor.set_terminal(PROMPT + "python main.py\n" + editor.traceback + "\n" + PROMPT)
        ago = time.monotonic() - self.times.pop("left config.py")
        film.caption = f"It fails: FileNotFoundError. The typo was last on screen {ago:.0f} s ago"
        yield 5.0

        film.step, film.caption = "4", "Ask ScreenSense to find the earlier mistake"
        anchor = editor.geometry().bottomRight()
        assistant.show()
        assistant.move(anchor.x() - assistant.width() - 10, anchor.y() - assistant.height() - 10)
        film.front(assistant)
        yield 1.0
        yield from self.click(assistant.capsule)
        yield 1.2
        yield from self.click(assistant.history_button)
        started = time.monotonic()
        film.speed = film.fast
        film.caption = "On this laptop: our reranker keeps the top 3 screenshots, 4-bit Qwen3-VL-2B picks one"

        def found():
            film.badge = f"▶▶ {film.fast}× faster · real time {time.monotonic() - started:.0f} s"
            return assistant.causal_preview.isVisible() and assistant.explain_button.isVisible()
        found.__name__ = "step 1 result"
        yield found
        self.times["step 1 (on-device model)"] = time.monotonic() - started
        film.speed, film.badge = 1, None
        film.caption = (f"Found in {self.times['step 1 (on-device model)']:.0f} s on the laptop: "
                        "the config.py screenshot, box on the causing line")
        yield 1.0
        film.still("step1")
        film.grab("assistant_step1", assistant)
        yield 4.5
        film.caption = "Click the result to see the boxed line in full"
        preview = assistant.causal_preview
        yield from self.click(preview, lambda: preview.mousePressEvent(None))
        yield self.modal_titled("Historical evidence")
        film.caption = "Step 1 result: the earlier screenshot, with a box on the causing line"
        yield 8.0
        yield from self.click(self.button(QApplication.activeModalWidget(), "Close"))
        yield 0.8
        if not self.with_ai:
            yield from self.finale()
            return

        film.step, film.caption = "5", "Step 2 (optional): ask Claude how to fix it"
        yield from self.click(assistant.explain_button)
        yield self.modal_titled("Review current error evidence")
        film.caption = "You approve exactly what is sent: first the error text…"
        yield 4.5
        yield from self.click(self.button(QApplication.activeModalWidget(), "Approve Selected Evidence"))
        yield self.modal_titled("Review historical evidence")
        film.caption = "…then the earlier screenshot and its text"
        yield 4.5
        yield from self.click(self.button(QApplication.activeModalWidget(), "Approve Selected Evidence"))
        yield self.modal_titled("Have you checked the screenshot")
        film.caption = "The app asks you to check the screenshot for secrets before it is sent"
        yield 4.5
        yield from self.click(QApplication.activeModalWidget().button(QMessageBox.StandardButton.Yes))
        yield self.modal_titled("The next request will send")
        yield 2.0
        yield from self.click(QApplication.activeModalWidget().button(QMessageBox.StandardButton.Yes))
        started = time.monotonic()
        film.speed = film.fast
        film.caption = "Claude reads only the approved evidence"

        def answered():
            film.badge = f"▶▶ {film.fast}× faster · real time {time.monotonic() - started:.0f} s"
            if dash.ai_last_status.startswith("Request failed"):
                raise RuntimeError("AI analysis failed: " + "; ".join(self.notes))
            return dash.ai_worker is None and len(dash.chat_history_data) >= 2
        answered.__name__ = "Claude's answer"
        yield answered
        self.times["step 2 (Claude)"] = time.monotonic() - started
        film.speed, film.badge = 1, None
        film.caption = (f"Step 2 result ({self.times['step 2 (Claude)']:.0f} s): Claude explains the cause "
                        "and gives the corrected line")
        chat = assistant.chat_history
        doc = chat.document()
        found_at = doc.find("ScreenSense", doc.characterCount(), QTextDocument.FindFlag.FindBackward)
        bar = chat.verticalScrollBar()
        top = bar.value()
        if not found_at.isNull():
            found_at.clearSelection()
            chat.setTextCursor(found_at)
            top = max(0, bar.value() + chat.cursorRect(found_at).top() - 8)
            bar.setValue(top)
        yield 0.5
        film.grab("assistant_step2", assistant)
        film.zoom = chat
        yield 5.0
        film.still("step2")
        span, steps = max(0, bar.maximum() - top), 200
        for k in range(steps):
            bar.setValue(top + span * (k + 1) // steps)
            yield 0.12
        yield 4.0
        film.zoom = None
        yield from self.finale()

    def finale(self):
        self.dash.stop_recording()
        self.film.card = ["Step 1 runs on the laptop. Step 2 is optional.",
                          f"Reranker + 4-bit Qwen3-VL-2B: {self.times['step 1 (on-device model)']:.0f} s "
                          "to the boxed line",
                          "Claude explains the fix, only with the evidence you approve"]
        yield 7.0

    def pick_file(self, name):
        item = self.editor.file_item(name)
        point = self.editor.tree.viewport().mapToGlobal(self.editor.tree.visualItemRect(item).center())
        yield self.move(point)
        self.film.ripple_at = time.monotonic()
        self.editor.open(name)
        yield 0.4
