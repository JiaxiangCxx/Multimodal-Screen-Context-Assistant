"""ScreenSense Batch 8.3: presentation only; evidence approval stays in dashboard."""
from html import escape
from PySide6.QtCore import (
    Qt, QPoint, QRect, QSize, QSettings,
    QPropertyAnimation, QEasingCurve,
    QTimer, QEvent,
)
from PySide6.QtGui import QTextCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QApplication, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QPlainTextEdit, QTextEdit, QMenu, QMessageBox,
    QStackedWidget, QFrame)
from .platform_support import UI_FONT_FAMILY
from PySide6.QtWidgets import QLayout, QDialog

CSS = '''
QWidget#shell {background:#101b29;border:1px solid #344b5b;border-radius:18px;}
QWidget {color:#e8f0f6;font-family:'Segoe UI';font-size:13px;}
QLabel {background:transparent;border:none;}
QPushButton {background:#192b3a;border:1px solid #304657;border-radius:10px;padding:10px;text-align:left;}
QPushButton:hover {background:#25434b;border-color:#5eead4;}
QPushButton:disabled {color:#718495;background:#172431;}
QPushButton#capsule {background:#1b3041;border:1px solid #45616c;border-radius:22px;text-align:center;font-weight:600;color:#b8f5e9;padding:0;}
QPushButton#send {background:#2dd4bf;color:#09242a;font-weight:700;text-align:center;}
QPushButton#small {background:transparent;border:none;padding:6px;text-align:center;}
QTextEdit,QPlainTextEdit {background:#0b1521;border:1px solid #344b5b;border-radius:12px;padding:10px;selection-background-color:#24565e;}
QTextEdit#history {background:transparent;border:none;padding:3px;}
QMenu {background:#192b3a;border:1px solid #344b5b;padding:5px;}
QMenu::item {padding:8px 18px;} QMenu::item:selected {background:#25434b;}
QDialog {background:#101b29;}
QDialog QScrollArea, QDialog QScrollArea QWidget {background:#0b1521;}
QRadioButton, QCheckBox {color:#e8f0f6;}
QPushButton#explain {background:#1b3041;border:1px solid #2dd4bf;color:#b8f5e9;font-weight:600;}
'''.replace("'Segoe UI'", f"'{UI_FONT_FAMILY}'")

class Composer(QPlainTextEdit):
    def __init__(self, submit):
        super().__init__(); self.submit = submit
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self.submit(); event.accept(); return
        super().keyPressEvent(event)

class ChatHistory(QTextEdit):
    def __init__(self, reset):
        super().__init__(); self.reset = reset; self.setReadOnly(True)
    def setPlainText(self, text):
        super().setPlainText(text); self.reset()

class DragButton(QPushButton):
    def __init__(self, text, owner):
        super().__init__(text); self.owner=owner; self.origin=None; self.moved=False
    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:
            self.origin=e.globalPosition().toPoint(); self.start=self.owner.pos(); self.moved=False
        super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        if self.origin is not None and e.buttons() & Qt.MouseButton.LeftButton:
            delta=e.globalPosition().toPoint()-self.origin
            if delta.manhattanLength()>=QApplication.startDragDistance(): self.moved=True
            if self.moved: self.owner.move(self.owner.clamp(QRect(self.start+delta,self.owner.size())).topLeft()); return
        super().mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        self.origin=None
        if self.moved:
            self.setDown(False); self.owner.save_position(); e.accept(); return
        super().mouseReleaseEvent(e)

class FloatingAssistant(QWidget):
    def __init__(self,dashboard):
        super().__init__(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        self.dashboard=dashboard; self.expanded=False; self.busy=False; self.unread=False
        self.setWindowTitle('ScreenSense Assistant'); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.settings=QSettings('ScreenSense','FloatingAssistant'); self.setStyleSheet(CSS)
        outer=QVBoxLayout(self); outer.setContentsMargins(0,0,0,0)
        self.stack=QStackedWidget(); outer.addWidget(self.stack)
        self.capsule=DragButton('◉  Ask ScreenSense   ⌃',self); self.capsule.setObjectName('capsule'); self.capsule.clicked.connect(self.expand)
        self.stack.addWidget(self.capsule)
        shell=QFrame(); shell.setObjectName('shell'); self.stack.addWidget(shell)
        layout=QVBoxLayout(shell); layout.setContentsMargins(16,14,16,12); layout.setSpacing(10)
        header=QHBoxLayout(); brand=DragButton('◉  ScreenSense',self); brand.setObjectName('small'); brand.setStyleSheet('font-size:18px;font-weight:600;color:#99f6e4;'); header.addWidget(brand); header.addStretch()
        self.clear_button=QPushButton('＋'); self.clear_button.setToolTip('New conversation'); self.clear_button.setObjectName('small'); self.clear_button.clicked.connect(self.new_chat); header.addWidget(self.clear_button)
        menu_button=QPushButton('⋯'); menu_button.setObjectName('small'); header.addWidget(menu_button)
        menu=QMenu(menu_button); menu.addAction('Open dashboard',dashboard.restore_from_tray); menu.addAction('Explore screen history',self.browse); menu.addAction('New conversation',self.new_chat)
        pin=menu.addAction('Always on top'); pin.setCheckable(True); pin.setChecked(True); pin.toggled.connect(self.set_pin)
        menu.addAction('Hide assistant',self.hide); menu_button.setMenu(menu)
        collapse=QPushButton('⌄'); collapse.setObjectName('small'); collapse.setToolTip('Collapse assistant'); collapse.clicked.connect(self.collapse); header.addWidget(collapse); layout.addLayout(header)
        self.request_status=QLabel('Ready · Evidence approval required'); self.request_status.setWordWrap(True); self.request_status.setStyleSheet('color:#91b9b7;font-size:11px;'); layout.addWidget(self.request_status)
        self.content=QStackedWidget(); layout.addWidget(self.content,1)
        welcome=QWidget(); w=QVBoxLayout(welcome); w.setContentsMargins(0,0,0,0); w.setSpacing(10); w.addStretch()
        logo=QLabel('◉'); logo.setAlignment(Qt.AlignmentFlag.AlignCenter); logo.setStyleSheet('font-size:42px;color:#5eead4;'); w.addWidget(logo)
        title=QLabel('How can I help you?'); title.setAlignment(Qt.AlignmentFlag.AlignCenter); title.setStyleSheet('font-size:23px;font-weight:600;'); w.addWidget(title)
        subtitle=QLabel('Understand your screen and solve problems.'); subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter); subtitle.setWordWrap(True); subtitle.setStyleSheet('color:#94a3b8;'); w.addWidget(subtitle); w.addSpacing(10)
        self.analyze_button=QPushButton('▣  Understand my screen\n     Analyze current approved activity'); self.analyze_button.clicked.connect(self.ask_ai); w.addWidget(self.analyze_button)
        self.history_button=QPushButton('⌕  Find my earlier mistake\n     Investigate the cause of an error'); self.history_button.clicked.connect(lambda: dashboard.find_causal_frame()); w.addWidget(self.history_button)
        self.browse_button=QPushButton('◷  Recall my activity\n     Explore previously recorded screenshots'); self.browse_button.clicked.connect(self.browse); w.addWidget(self.browse_button); w.addStretch(); self.content.addWidget(welcome)
        self.chat_history=ChatHistory(lambda:self.content.setCurrentIndex(0)); self.chat_history.setObjectName('history'); self.content.addWidget(self.chat_history)
        self.causal_preview=QLabel(); self.causal_preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.causal_preview.setScaledContents(False); self.causal_preview.setMaximumHeight(180); self.causal_preview.hide(); layout.addWidget(self.causal_preview)
        self.explain_button=QPushButton(); self.explain_button.setObjectName('explain'); self.explain_button.hide(); self.explain_button.clicked.connect(self._explain); self._explain_callback=None; layout.addWidget(self.explain_button)
        self.question_input=Composer(self.send_question); self.question_input.setPlaceholderText('Ask anything about your screen…'); self.question_input.setFixedHeight(76); layout.addWidget(self.question_input)
        actions=QHBoxLayout(); more=QPushButton('Quick actions'); more.setObjectName('small'); action_menu=QMenu(more); action_menu.addAction('Analyze current screen',self.ask_ai); action_menu.addAction('Find earlier mistake',lambda:dashboard.find_causal_frame() if not self.busy else None); action_menu.addAction('Explore history',self.browse); more.setMenu(action_menu); actions.addWidget(more); actions.addStretch()
        self.send_button=QPushButton('Send ↑'); self.send_button.setObjectName('send'); self.send_button.clicked.connect(self.send_question); actions.addWidget(self.send_button); layout.addLayout(actions)
        footer=QLabel('Your evidence. Your permission.'); footer.setAlignment(Qt.AlignmentFlag.AlignCenter); footer.setStyleSheet('font-size:11px;color:#8198aa;'); layout.addWidget(footer)
        self.animation=QPropertyAnimation(self,b'geometry',self); self.animation.setDuration(200); self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self.finish_animation)
        self.escape=QShortcut(QKeySequence('Esc'),self); self.escape.activated.connect(self.collapse)
                # Configure the collapsed layout before showing.
        self.layout().setSizeConstraint(
            QLayout.SizeConstraint.SetNoConstraint
        )

        self.setMinimumSize(0, 0)
        self.stack.setMinimumSize(0, 0)

        self.expanded = False
        self.stack.setCurrentIndex(0)

        self.resize(190, 46)

        area = QApplication.primaryScreen().availableGeometry()

        default = QPoint(
            area.right() - 210,
            area.bottom() - 66,
        )

        pos = self.settings.value(
            "position",
            default,
        )

        if not isinstance(pos, QPoint):
            pos = default

        target = self.clamp(
            QRect(pos, QSize(190, 46))
        )

        self.setGeometry(target)

        # Track modal dialogs throughout ScreenSense.
        self._active_dialogs = set()
        self._restore_after_dialog = False

        QApplication.instance().installEventFilter(self)

        # Show after Qt completes initial layout processing.
        QTimer.singleShot(
            0,
            self.initialize_capsule,
        )
    def initialize_capsule(self):

        self.animation.stop()

        self.expanded = False

        self.stack.setCurrentIndex(0)

        self.layout().setSizeConstraint(
            QLayout.SizeConstraint.SetNoConstraint
        )

        self.setMinimumSize(0, 0)

        target = self.clamp(
            QRect(
                self.pos(),
                QSize(190, 46),
            )
        )

        self.setGeometry(target)

        self.update_capsule()

        self.show()

        self.setGeometry(target)

        self.raise_()

    def eventFilter(self, obj, event):

        if isinstance(obj, QDialog):

            if event.type() == QEvent.Type.Show:

                if obj.isModal():

                    if not self._restore_after_dialog:
                        self._restore_after_dialog = (
                            self.isVisible()
                        )

                    self.animation.stop()
                    self.hide()

            elif event.type() in (
                QEvent.Type.Hide,
                QEvent.Type.Close,
            ):

                QTimer.singleShot(
                    100,
                    self.restore_after_dialog,
                )

        return super().eventFilter(obj, event)


    def restore_after_dialog(self):

        if getattr(self.dashboard, "_exit_requested", False):
            self._restore_after_dialog = False
            return

        if not self._restore_after_dialog:
            return

        if QApplication.activeModalWidget() is not None:

            QTimer.singleShot(
                150,
                self.restore_after_dialog,
            )

            return

        self._active_dialogs.clear()
        self._restore_after_dialog = False

        width, height = (
            (440, 640)
            if self.expanded
            else (190, 46)
        )

        target = self.clamp(
            QRect(
                self.pos(),
                QSize(width, height),
            )
        )

        self.stack.setCurrentIndex(
            1 if self.expanded else 0
        )

        self.setGeometry(target)
        self.show()
        self.raise_()

    def clamp(self,rect):
        screen=QApplication.screenAt(rect.center()) or QApplication.primaryScreen(); a=screen.availableGeometry()
        width=min(rect.width(),a.width()); height=min(rect.height(),a.height())
        return QRect(max(a.left(),min(rect.x(),a.right()-width+1)),max(a.top(),min(rect.y(),a.bottom()-height+1)),width,height)
    def save_position(self):
        p=self.geometry().bottomRight()-QPoint(189,45) if self.expanded else self.pos(); self.settings.setValue('position',p)
    def transition(self,expanded):
        self.animation.stop(); anchor=self.geometry().bottomRight(); self.expanded=expanded
        self.stack.setCurrentIndex(1 if expanded else 0)
        # Disable layout minimum during geometry animation.
        from PySide6.QtWidgets import QLayout
        self.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint); self.setMinimumSize(0,0)
        width,height=(440,640) if expanded else (190,46)
        target=self.clamp(QRect(anchor-QPoint(width-1,height-1), QSize(width,height)))
        self.animation.setStartValue(self.geometry()); self.animation.setEndValue(target); self.animation.start()
    def finish_animation(self):
        self.save_position()
        if self.expanded: self.question_input.setFocus()
    
    def expand(self):

        modal = QApplication.activeModalWidget()

        if modal is not None:
            modal.raise_()
            modal.activateWindow()
            return

        self._active_dialogs.clear()
        self._restore_after_dialog = False

        self.unread = False
        self.update_capsule()

        self.show()
        self.raise_()
        self.activateWindow()

        if not self.expanded:
            self.transition(True)

    def collapse(self):
        if self.expanded: self.transition(False)
    def toggle(self):
        if self.isVisible() and self.expanded: self.collapse()
        else: self.expand()
    def set_pin(self,checked):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,checked); self.show()
    def update_capsule(self):
        self.capsule.setText('◉  Working…' if self.busy else ('●  Answer ready  ⌃' if self.unread else '◉  Ask ScreenSense   ⌃'))
    def set_request_state(self,busy,status=None):
        self.busy=busy
        for button in (self.send_button,self.analyze_button,self.clear_button,self.history_button,self.browse_button): button.setEnabled(not busy)
        if status is not None: self.request_status.setText(status)
        self.update_capsule()
    def new_chat(self):
        if not self.busy: self.dashboard.clear_chat()
    def browse(self):
        if not self.busy: self.dashboard.browse_historical_frame()
    def send_question(self):
        if self.busy: return
        question=self.question_input.toPlainText().strip()
        if not question: return
        self.dashboard.analyze_live(question=question,chat=True)
    def ask_ai(self):
        if not self.busy: self.dashboard.analyze_live(chat=True)
    def offer_explanation(self, callback, provider):
        """Step 2 is optional: show a button under the Step 1 result instead of a dialog,
        so the boxed screenshot stays visible while the user decides."""
        self._explain_callback = callback
        self.explain_button.setText(f'✦  Explain the fix with {provider}\n     You review what is sent first')
        self.explain_button.setEnabled(True)
        self.explain_button.show()
    def clear_explanation(self):
        self._explain_callback = None
        self.explain_button.hide()
    def _explain(self):
        callback, self._explain_callback = self._explain_callback, None
        self.explain_button.hide()
        if callback is not None and not self.busy:
            callback()
    def append_message(self,speaker,message):
        self.content.setCurrentIndex(1); cursor=self.chat_history.textCursor(); cursor.movePosition(QTextCursor.MoveOperation.End)
        user=speaker=='You'; color='#99f6e4' if user else '#b9cddd'
        if speaker=='ScreenSense':
            # AI answers come as Markdown: show headings, bold and code as such (images are not loaded).
            cursor.insertHtml(f'<p style="color:{color};font-weight:600">{escape(str(speaker))}</p>')
            cursor.insertBlock(); cursor.insertMarkdown(str(message).replace('![','[')); cursor.insertHtml('<br>')
        else:
            cursor.insertHtml(f'<p style="color:{color};font-weight:600">{escape(str(speaker))}</p><p style="color:#e8f0f6;background-color:{"#24434c" if user else "#101b29"};white-space:pre-wrap">{escape(str(message)).replace(chr(10),"<br>")}</p><br>')
        self.chat_history.setTextCursor(cursor); self.chat_history.ensureCursorVisible()
        if not self.expanded: self.unread=True; self.update_capsule()
    def closeEvent(self,event):
        self.collapse(); event.ignore()
