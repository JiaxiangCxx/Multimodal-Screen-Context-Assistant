"""ScreenSense polished dark dashboard. Only explicit window approval is functional."""
import sys
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QPointF, QSize, QFileInfo, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QLinearGradient, QFont, QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
 QFrame, QLabel, QPushButton, QStackedWidget, QScrollArea, QListWidget,
 QListWidgetItem, QMessageBox, QGridLayout, QSizePolicy, QStyle, QFileIconProvider, QDialog, QDialogButtonBox, QFileDialog, QSlider, QAbstractItemView, QPlainTextEdit)
from .approval_manager import ApprovalManager
from .single_frame_capture import capture_one_frame, CaptureDenied
from .workflow.multi_window_coordinator import MultiWindowCoordinator
from .recording_library import list_sessions, delete_session, export_mp4, LibraryError
from .window_discovery import discover_windows, validate_approved_window
from .process_identity import get_process_creation_time, get_process_executable
from .platform_support import UI_FONT_FAMILY
from PySide6.QtGui import QPixmap
from .intelligence_pipeline import process_session, read_selected_keyframes
from .ai_consent_dialog import AIConsentDialog
from .ai_request import (
    analyze_approved_evidence,
    validate_approved_evidence,
    AIRequestValidationError,
    provider_label,
)
from .temporal_events import read_temporal_events
from .ocr_engine import read_ocr_index
from .ai_request import AIRequestError
from .historical_retrieval import frames_at
from .causal_ui import (
    CausalWorker,
    HistoricalScopeDialog,
    review,
)
from .live_evidence import get_live_evidence, LiveEvidenceError

CSS = '''
QMainWindow,QWidget#root,QWidget#page{background:#071225;color:#ECF5FF}
QFrame#sidebar{background:#0D1A30;border-right:1px solid #1E3655}
QLabel{color:#F0F6FF;font-family:'Segoe UI'}
QLabel#muted{color:#94ACCA;font-size:12px}
QLabel#heading{font-size:29px;font-weight:750}
QLabel#section{font-size:16px;font-weight:700}
QFrame#card{background:#12233F;border:1px solid #294366;border-radius:17px}
QFrame#teal{background:#0E3047;border:1px solid #157C91;border-radius:17px}
QFrame#tile{background:#1A3050;border:1px solid #304C73;border-radius:12px}
QFrame#tile:hover{background:#214166;border-color:#398CFF}
QFrame#status{background:#172B49;border:1px solid #2D4668;border-radius:11px}
QPushButton{background:#1B3355;color:#EDF5FF;border:1px solid #365479;border-radius:10px;padding:9px 13px;font:13px 'Segoe UI'}
QPushButton:hover{background:#27456F;border-color:#529EFF}
QPushButton#nav{background:transparent;border:none;text-align:left;padding:11px 14px;font-size:13px;color:#B8CBE5}
QPushButton#nav:hover{background:#142C4D}
QPushButton#nav:checked{background:#194E9B;border:1px solid #338FFF;color:white;font-weight:700}
QPushButton#primary{background:#087CF8;color:white;font-size:16px;font-weight:700;border:1px solid #50C7FF;padding:15px}
QPushButton#primary:hover{background:#188BFF}
QPushButton#primary:disabled{background:#1166C7;color:#E8F2FF;border:1px solid #4EACFF}
QPushButton#circle{background:#153C6B;border:1px solid #398BE6;border-radius:26px;padding:0}
QPushButton#circle:disabled{color:#7FC8FF}
QListWidget{background:#10213A;color:#EDF5FF;border:1px solid #2B476B;border-radius:12px;padding:6px}
QListWidget::item{padding:10px;border-radius:8px}
QListWidget::item:selected{background:#175AAB;color:white}
QDialog{background:#0D1A30}
QRadioButton,QCheckBox{color:#ECF5FF}
QScrollArea{border:none;background:#071225}
QScrollBar:vertical{background:#0B1A2D;width:9px}
QScrollBar::handle:vertical{background:#31537D;border-radius:4px}
'''.replace("'Segoe UI'", f"'{UI_FONT_FAMILY}'")

def label(value,role=None,style=None):
    w=QLabel(value);w.setWordWrap(True)
    if role:w.setObjectName(role)
    if style:w.setStyleSheet(style)
    return w

def frame(kind='card'):
    w=QFrame();w.setObjectName(kind);return w

def column(parent,margins=(18,16,18,16),gap=10):
    l=QVBoxLayout(parent);l.setContentsMargins(*margins);l.setSpacing(gap);return l

def icon_for_pid(pid):
    """Best-effort real application icon; never guess an icon from a title."""
    try:
        path=get_process_executable(int(pid))
    except (OSError,ValueError,TypeError):
        return QIcon()
    if not path:return QIcon()
    executable=Path(path)
    if sys.platform=='darwin':
        # Use the enclosing .app bundle so Finder's application icon is shown.
        bundle=next((p for p in executable.parents if p.suffix=='.app'),None)
        if bundle is not None:executable=bundle
    if not executable.exists():return QIcon()
    return QFileIconProvider().icon(QFileInfo(str(executable)))


def open_in_file_manager(path):
    """Open a folder in Explorer (Windows) or Finder (macOS)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

class WaveHeader(QWidget):
    def __init__(self):super().__init__();self.setMinimumHeight(115)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w=self.width();h=self.height()
        for offset,color,alpha in [(0,'#07365F',155),(10,'#0876B6',120),(21,'#03A8E3',75)]:
            path=QPainterPath(QPointF(w*.45,h-7-offset*.3))
            path.cubicTo(w*.61,h-12-offset,w*.63,-8+offset*.25,w*.77,h*.38+offset*.4)
            path.cubicTo(w*.89,h*.96-offset*.3,w*.93,h*.57,w,h*.67-offset*.15)
            path.lineTo(w,h);path.lineTo(w*.45,h);path.closeSubpath()
            c=QColor(color);c.setAlpha(alpha);p.fillPath(path,c)
        p.end()

class CircleStep(QWidget):
    def __init__(self,symbol,caption,color='#69C8FF'):
        super().__init__();v=QVBoxLayout(self);v.setContentsMargins(0,4,0,0);v.setSpacing(8)
        circle=QLabel(symbol);circle.setFixedSize(62,62);circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        circle.setStyleSheet(f'background:#143D6C;border:2px solid {color};border-radius:31px;color:{color};font-size:26px;font-weight:700;')
        v.addWidget(circle,alignment=Qt.AlignmentFlag.AlignHCenter)
        cap=label(caption,style='font-size:12px;color:#EAF3FF;');cap.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(cap)

class ApprovedTile(QFrame):
    def __init__(self,approval,callback):
        super().__init__();self.setObjectName('tile');self.setMinimumWidth(116)
        v=column(self,(9,12,9,10),6)
        appicon=QLabel();appicon.setAlignment(Qt.AlignmentFlag.AlignCenter);appicon.setFixedHeight(42)
        ico=icon_for_pid(approval.pid)
        if ico.isNull():ico=QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        appicon.setPixmap(ico.pixmap(QSize(38,38)));v.addWidget(appicon)
        title=label(approval.title[:19]+('…' if len(approval.title)>19 else ''),style='font-size:11px;color:white;')
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter);title.setToolTip(approval.title);v.addWidget(title)
        status=label('● Approved',style='font-size:10px;color:#6CE6AC;');status.setAlignment(Qt.AlignmentFlag.AlignHCenter);v.addWidget(status)
        self.setToolTip(f'{approval.title}\nPID: {approval.pid}\nApproved for this session')
        self.mousePressEvent=lambda event:callback()

class CaptureWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, manager, hwnd, output_dir, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.hwnd = hwnd
        self.output_dir = output_dir

    def run(self):
        try:
            result = capture_one_frame(self.manager, self.hwnd, self.output_dir)
            self.completed.emit(str(result.image_path))
        except Exception as exc:
            self.failed.emit(str(exc))


class RecordingWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller

    def run(self):
        try:
            directory = self.controller.run()
            self.completed.emit(str(directory))
        except Exception as exc:
            self.failed.emit(str(exc))


class WorkflowStartWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, coordinator, hwnds, parent=None):
        super().__init__(parent)
        self.coordinator = coordinator
        self.hwnds = list(hwnds)

    def run(self):
        try:
            self.completed.emit(self.coordinator.start(self.hwnds))
        except Exception as exc:
            self.failed.emit(str(exc))


class WorkflowStopWorker(QThread):
    completed = Signal(bool)
    failed = Signal(str)

    def __init__(self, coordinator, parent=None):
        super().__init__(parent)
        self.coordinator = coordinator

    def run(self):
        try:
            self.completed.emit(self.coordinator.stop(timeout=10.0))
        except Exception as exc:
            self.failed.emit(str(exc))


class ScreenshotPreview(QDialog):
    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.image_path = Path(image_path)
        self.setWindowTitle('ScreenSense — Captured Screenshot')
        self.resize(800, 600)
        self.setStyleSheet(CSS)
        layout = QVBoxLayout(self)
        layout.addWidget(label(self.image_path.name, 'section'))
        scroll = QScrollArea()
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QPixmap(str(self.image_path))
        if image.isNull():
            image_label.setText('Could not load the saved image.')
        else:
            image_label.setPixmap(image.scaled(QSize(1100, 740), Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        scroll.setWidget(image_label)
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        actions = QHBoxLayout()
        folder = QPushButton('Open Captures Folder')
        folder.clicked.connect(self.open_folder)
        close = QPushButton('Close')
        close.clicked.connect(self.accept)
        actions.addWidget(folder)
        actions.addStretch()
        actions.addWidget(close)
        layout.addLayout(actions)

    def open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.image_path.parent)))


class ExportWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)
    def __init__(self, session, output, parent=None):
        super().__init__(parent);self.session=session;self.output=output
    def run(self):
        try:self.completed.emit(str(export_mp4(self.session, self.output)))
        except Exception as exc:self.failed.emit(str(exc))


class ProcessingWorker(QThread):
    completed = Signal(dict)
    failed = Signal(str)

    def __init__(self, session_dir, db_path, parent=None):
        super().__init__(parent)
        self.session_dir = Path(session_dir)
        self.db_path = Path(db_path)

    def run(self):
        try:
            self.completed.emit(process_session(self.session_dir, self.db_path))
        except Exception as exc:
            self.failed.emit(f'{self.session_dir.name}: {exc}')


class SessionViewer(QDialog):
    def __init__(self, session, parent=None):
        super().__init__(parent);self.session=session;self.index=0
        self.setWindowTitle('ScreenSense Playback — '+session.title);self.resize(900,650)
        self.setStyleSheet(CSS)
        layout=QVBoxLayout(self)
        layout.addWidget(label(session.title,'section'))
        self.image=QLabel('No frames');self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(400,300);self.image.setStyleSheet('background:#09172C;border:1px solid #294366;')
        layout.addWidget(self.image,1)
        self.position=label('');layout.addWidget(self.position)
        self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,max(0,len(session.frames)-1))
        self.slider.valueChanged.connect(self.show_frame);layout.addWidget(self.slider)
        controls=QHBoxLayout();self.play=QPushButton('Play');self.play.clicked.connect(self.toggle_play)
        controls.addWidget(self.play)
        prev=QPushButton('Previous');prev.clicked.connect(lambda:self.slider.setValue(max(0,self.slider.value()-1)));controls.addWidget(prev)
        nxt=QPushButton('Next');nxt.clicked.connect(lambda:self.slider.setValue(min(self.slider.maximum(),self.slider.value()+1)));controls.addWidget(nxt)
        layout.addLayout(controls)
        self.timer=QTimer(self);self.timer.timeout.connect(self.advance)
        self.show_frame(0)
    def show_frame(self, index):
        self.index=index
        if not self.session.frames:
            self.position.setText('No frames in this session');self.play.setEnabled(False);return
        pix=QPixmap(str(self.session.frames[index]))
        if pix.isNull():self.image.setText('Unable to decode this frame')
        else:self.image.setPixmap(pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        self.position.setText(f'Frame {index+1} / {len(self.session.frames)}  •  approximately {index*self.session.interval_seconds:.1f} s')
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.session.frames:self.show_frame(self.index)
    def toggle_play(self):
        if self.timer.isActive():self.timer.stop();self.play.setText('Play')
        else:
            if self.index>=len(self.session.frames)-1:self.slider.setValue(0)
            self.timer.start(max(200,int(self.session.interval_seconds*1000)));self.play.setText('Pause')
    def advance(self):
        if self.index>=len(self.session.frames)-1:self.timer.stop();self.play.setText('Play')
        else:self.slider.setValue(self.index+1)
    def closeEvent(self,event):self.timer.stop();super().closeEvent(event)


class EventTimelineDialog(QDialog):
    """Local event browser showing original, unmodified PNG evidence."""
    def __init__(self, session, events, parent=None):
        super().__init__(parent)
        self.events = events
        self.setWindowTitle('ScreenSense — Visual Event Timeline — ' + session.title)
        self.resize(960, 680)
        self.setStyleSheet(CSS)
        layout = QVBoxLayout(self)
        layout.addWidget(label(session.title + ' — Visual Event Timeline', 'section'))
        layout.addWidget(label('Rule-based visual observations only. No OCR or error diagnosis yet.', 'muted'))
        self.items = QListWidget()
        self.items.setMinimumHeight(180)
        for index, event in enumerate(events):
            description = event['description']
            self.items.addItem(f"{index + 1}. {event['start_time']}  |  {event['type'].replace('_', ' ')}  |  {description}")
        layout.addWidget(self.items, 1)
        self.detail = label('', 'muted')
        layout.addWidget(self.detail)
        self.image = QLabel('Select an event to inspect its original PNG evidence')
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(350, 240)
        self.image.setStyleSheet('background:#09172C;border:1px solid #294366;')
        layout.addWidget(self.image, 2)
        controls = QHBoxLayout()
        self.open_button = QPushButton('Review Evidence Frames')
        self.open_button.clicked.connect(self.open_evidence)
        controls.addWidget(self.open_button)
        close = QPushButton('Close')
        close.clicked.connect(self.accept)
        controls.addWidget(close)
        layout.addLayout(controls)
        self.items.currentRowChanged.connect(self.show_event)
        if events:
            self.items.setCurrentRow(0)
        else:
            self.open_button.setEnabled(False)
            self.detail.setText('No visual events were extracted.')

    def show_event(self, index):
        if index < 0 or index >= len(self.events):
            self.open_button.setEnabled(False)
            return
        event = self.events[index]
        self.open_button.setEnabled(True)
        self.detail.setText(f"{event['type'].replace('_', ' ').title()}  |  "
                            f"{event['start_time']} → {event['end_time']}  |  "
                            f"{event['frame_count']} frame(s)  |  {event['description']}")
        pix = QPixmap(str(event['evidence'][0]))
        if pix.isNull():
            self.image.setText('Unable to load original evidence PNG')
        else:
            self.image.setPixmap(pix.scaled(QSize(840, 350),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def open_evidence(self):
        index = self.items.currentRow()
        if index < 0 or index >= len(self.events):
            return
        from types import SimpleNamespace
        paths = self.events[index]['evidence']
        view = SimpleNamespace(title='Original Evidence — Visual Event',
                               frames=paths, interval_seconds=1.0)
        SessionViewer(view, self).exec()


class OCRReviewDialog(QDialog):
    """Inspect locally recognized text and its original screenshot."""
    def __init__(self, session, entries, parent=None):
        super().__init__(parent)
        self.entries = entries
        self.setWindowTitle('ScreenSense — Extracted Text — ' + session.title)
        self.resize(960, 700)
        self.setStyleSheet(CSS)
        layout = QVBoxLayout(self)
        layout.addWidget(label('Local OCR — ' + session.title, 'section'))
        layout.addWidget(label('OCR may contain mistakes. Compare text with the original PNG.', 'muted'))
        self.items = QListWidget()
        for i, entry in enumerate(entries):
            preview = ' '.join(entry['text'].split())[:90] or '(no readable text)'
            self.items.addItem(f"{i+1}. {entry['captured_at']}  |  {preview}")
        layout.addWidget(self.items, 1)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText('Select a keyframe to review extracted text')
        layout.addWidget(self.text, 2)
        self.image = QLabel('Original screenshot preview')
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumHeight(200)
        layout.addWidget(self.image, 2)
        buttons = QHBoxLayout()
        evidence = QPushButton('Open Original Evidence')
        evidence.clicked.connect(self.open_evidence)
        buttons.addWidget(evidence)
        close = QPushButton('Close')
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.items.currentRowChanged.connect(self.show_entry)
        if entries:
            self.items.setCurrentRow(0)
        else:
            evidence.setEnabled(False)

    def show_entry(self, index):
        if index < 0 or index >= len(self.entries):
            return
        entry = self.entries[index]
        self.text.setPlainText(entry['text'])
        pix = QPixmap(str(entry['frame']))
        if pix.isNull():
            self.image.setText('Original evidence PNG unavailable')
        else:
            self.image.setPixmap(pix.scaled(QSize(840, 270),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

    def open_evidence(self):
        index = self.items.currentRow()
        if 0 <= index < len(self.entries):
            ScreenshotPreview(self.entries[index]['frame'], self).exec()


class AIAnalysisWorker(QThread):
    """Run a local mock AI analysis without blocking the GUI."""

    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, evidence, parent=None, question=None, history=None):
        super().__init__(parent)
        self.evidence = evidence
        self.question = question
        self.history = history or []

    def run(self):
        try:
            explanation = analyze_approved_evidence(
                self.evidence,
                allow_network=True,
                question=self.question,
                history=self.history,
            )

            self.completed.emit(explanation)

        except AIRequestError as exc:
            self.failed.emit(str(exc))

        except Exception:
            self.failed.emit(
                "AI analysis failed due to an unexpected error."
            )


class AIResultDialog(QDialog):
    """Display a troubleshooting explanation."""

    def __init__(self, explanation, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ScreenSense — AI Analysis")
        self.resize(760, 560)
        self.setStyleSheet(CSS)

        layout = QVBoxLayout(self)

        heading = QLabel("ScreenSense — Troubleshooting Analysis")
        heading.setWordWrap(True)
        layout.addWidget(heading)

        notice = QLabel(
            "AI-generated analysis based on your explicitly approved evidence."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)

        self.result_text = QPlainTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setPlainText(explanation)
        layout.addWidget(self.result_text)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)
class LiveEvidenceWorker(QThread):
    completed = Signal(dict)
    failed = Signal(str)

    def __init__(self, coordinator, hwnd, parent=None):
        super().__init__(parent)
        self.coordinator = coordinator
        self.hwnd = hwnd

    def run(self):
        try:
            evidence = get_live_evidence(
                self.coordinator,
                self.hwnd,
            )
            self.completed.emit(evidence)
        except LiveEvidenceError as exc:
            self.failed.emit(str(exc))
        except Exception:
            self.failed.emit("Unable to retrieve live screen evidence.")
from .floating_assistant import FloatingAssistant

class ScreenSense(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('ScreenSense');self.resize(1450,860);self.setMinimumSize(1030,690)
        self.setStyleSheet(CSS);self.manager=ApprovalManager(validate_approved_window,get_process_creation_time)
        self.nav={};self.pages={};self.discovered=[];self.capture_worker=None;self.closing_after_capture=False;self.recording_worker=None;self.recording_controller=None;self.export_worker=None;self.coordinator=None;self.workflow_start_worker=None;self.workflow_stop_worker=None;self.workflow_closing=False
        self.window_jobs = {}  # HWND -> independently controlled workflow
        self.processing_worker = None
        self.ai_worker = None
        self.live_evidence_worker = None
        self.chat_history_data = []
        self.pending_ai_chat = False
        self.pending_ai_question = None
        self.active_ai_question = None
        self.active_ai_history = []
        self.active_ai_chat = False
        self.ai_last_status = "Ready · New evidence approval required"
        self.processing_queue = []
        self.processing_pending = set()
        self.processing_errors = []
        self.processing_notice = ""
        self.job_timer = QTimer(self);self.job_timer.timeout.connect(self.poll_workflow);self.job_timer.start(500)
        root=QWidget();root.setObjectName('root');self.setCentralWidget(root)
        shell=QHBoxLayout(root);shell.setContentsMargins(0,0,0,0);shell.setSpacing(0)
        side=frame('sidebar');side.setFixedWidth(235);sv=column(side,(14,26,14,16),6)
        brand=QHBoxLayout();logo=label('▣',style='font-size:29px;color:#4CC4FF;');brand.addWidget(logo)
        brand.addWidget(label('ScreenSense',style='font-size:21px;font-weight:750;color:white;'));brand.addStretch();sv.addLayout(brand)
        sv.addSpacing(25)
        icons=[('Home',QStyle.StandardPixmap.SP_DirHomeIcon),('Recording Setup',QStyle.StandardPixmap.SP_FileDialogDetailedView),('Live Recording',QStyle.StandardPixmap.SP_MediaPlay),('Applications',QStyle.StandardPixmap.SP_ComputerIcon),('History',QStyle.StandardPixmap.SP_BrowserReload),('Ask ScreenSense',QStyle.StandardPixmap.SP_MessageBoxInformation),('Privacy Center',QStyle.StandardPixmap.SP_DialogApplyButton),('Settings',QStyle.StandardPixmap.SP_FileDialogContentsView),('Notifications',QStyle.StandardPixmap.SP_MessageBoxWarning),('Help & About',QStyle.StandardPixmap.SP_DialogHelpButton)]
        for name,icon in icons:
            b=QPushButton('  '+name);b.setObjectName('nav');b.setIcon(self.style().standardIcon(icon));b.setIconSize(QSize(19,19));b.setCheckable(True)
            b.clicked.connect(lambda checked=False,n=name:self.show_page(n));sv.addWidget(b);self.nav[name]=b
        sv.addStretch();badge=frame('status');bv=column(badge,(12,12,12,12),3)
        bv.addWidget(label('✓  Privacy first',style='font-size:13px;color:#83E8B8;font-weight:700;'))
        bv.addWidget(label('Session-only approvals',role='muted'));sv.addWidget(badge);shell.addWidget(side)
        self.stack=QStackedWidget();shell.addWidget(self.stack,1)
        self.build_home();self.build_applications();self.build_history()
        messages=[('Recording Setup','Recording settings will be available when the capture engine is connected.'),('Live Recording','Use Home to start, pause, resume or stop explicitly selected approved windows.'),('Ask ScreenSense','AI search and troubleshooting are planned for later phases.'),('Privacy Center','Approvals are session-only. Encryption, masking and retention controls are not implemented.'),('Settings','Recording and storage settings will be added as their engines are built.'),('Notifications','No notifications. Capture-related alerts will appear here later.'),('Help & About','ScreenSense is under active development. Window discovery and approvals are functional.')]
        for name,message in messages:self.placeholder(name,message)
        self.show_page('Home');self.timer=QTimer(self);self.timer.timeout.connect(self.revalidate);self.timer.start(3000)
        self._exit_requested = False
        self.setup_system_tray()
        self.register_global_shortcut()
        self.floating_assistant = FloatingAssistant(self)
    def page(self,name):
        sc=QScrollArea();sc.setWidgetResizable(True);body=QWidget();body.setObjectName('page')
        layout=QVBoxLayout(body);layout.setContentsMargins(26,20,26,25);layout.setSpacing(18)
        sc.setWidget(body);self.stack.addWidget(sc);self.pages[name]=sc;return layout

    def build_home(self):
        v=self.page('Home');header=WaveHeader();overlay=QVBoxLayout(header);overlay.setContentsMargins(6,8,0,0)
        overlay.addWidget(label('Welcome to ScreenSense','heading'))
        overlay.addWidget(label('Your privacy-first screen memory and troubleshooting assistant','muted'))
        overlay.addStretch();v.addWidget(header)
        top=QHBoxLayout();top.setSpacing(16)
        guide=frame('teal');g=column(guide,(21,19,21,20),15);g.addWidget(label('Get Started with ScreenSense','section'))
        steps=QHBoxLayout();steps.setSpacing(3)
        for i,(sym,caption,color) in enumerate([('✓','Set Up\nPermissions','#5AE69B'),('▣','Choose\nApplications','#52C7FF'),('⚙','Configure\nRecording','#85B8FF'),('▶','Start\nRecording','#85B8FF')]):
            steps.addWidget(CircleStep(sym,caption,color),1)
            if i<3:
                arrow=label('›',style='font-size:27px;color:#66BFFF;');arrow.setFixedWidth(17)
                steps.addWidget(arrow,alignment=Qt.AlignmentFlag.AlignVCenter)
        g.addLayout(steps);top.addWidget(guide,2)
        rec=frame();r=column(rec,(18,18,18,18),13)
        start=QPushButton('▶   Start Recording');start.setObjectName('primary');start.setMinimumHeight(64)
        start.setEnabled(True);start.setToolTip('Choose one or more approved windows to record');start.clicked.connect(self.start_recording);r.addWidget(start);self.start_record_button=start
        actions=QHBoxLayout();self.pause_button=QPushButton('Pause All');self.pause_button.clicked.connect(self.toggle_pause);self.pause_button.setEnabled(False);actions.addWidget(self.pause_button);self.stop_button=QPushButton('Stop All');self.stop_button.clicked.connect(self.stop_recording);self.stop_button.setEnabled(False);actions.addWidget(self.stop_button);r.addLayout(actions)
        live_button = QPushButton("Ask AI While Recording")
        live_button.clicked.connect(self.analyze_live)
        r.addWidget(live_button)
        state=frame('status');s=column(state,(13,12,13,12),4)
        self.recording_status=label('●   Not Recording',style='font-size:14px;font-weight:700;');s.addWidget(self.recording_status)
        self.recording_detail=label('Selected approved windows · PNG frames · 1 frame/second','muted');s.addWidget(self.recording_detail);r.addWidget(state);r.addStretch();top.addWidget(rec,1)
        v.addLayout(top)
        v.addWidget(label('Individual Window Controls', 'section'))
        self.live_windows = QListWidget();self.live_windows.setMinimumHeight(110);v.addWidget(self.live_windows)
        per_window = QHBoxLayout()
        for caption, method in [('Start / Restart Selected', self.start_selected_window), ('Pause Selected', self.pause_selected_window), ('Resume Selected', self.resume_selected_window), ('Stop Selected', self.stop_selected_window)]:
            button = QPushButton(caption);button.clicked.connect(method);per_window.addWidget(button)
        v.addLayout(per_window)
        middle=QHBoxLayout();middle.setSpacing(16)
        apps=frame();a=column(apps,(19,17,19,17),11)
        bar=QHBoxLayout();bar.addWidget(label('▦  Approved Applications','section'));bar.addStretch()
        manage=QPushButton('Manage  ›');manage.clicked.connect(lambda:self.show_page('Applications'));bar.addWidget(manage);a.addLayout(bar)
        self.home_count=label('0 approved windows','muted');a.addWidget(self.home_count)
        self.app_cards=QHBoxLayout();self.app_cards.setSpacing(9);a.addLayout(self.app_cards);a.addStretch();middle.addWidget(apps,1)
        recent=frame();rr=column(recent,(20,18,20,18),10);rr.addWidget(label('◷  Recent Activity','section'))
        rr.addStretch();empty=label('No recordings yet',style='font-size:15px;font-weight:650;color:#D7E7FB;');empty.setAlignment(Qt.AlignmentFlag.AlignCenter);rr.addWidget(empty)
        explanation=label('Your saved sessions will appear here after recording is implemented.','muted');explanation.setAlignment(Qt.AlignmentFlag.AlignCenter);rr.addWidget(explanation)
        rr.addStretch();open_rec=QPushButton('Open Recordings Folder');open_rec.clicked.connect(self.open_recordings_folder);rr.addWidget(open_rec);middle.addWidget(recent,1);v.addLayout(middle)
        bottom=QHBoxLayout();bottom.setSpacing(16)
        for heading,lines in [('▤  Storage Usage',['Not tracked yet']),('▣  Capture Mode',['Approved windows · PNG frame sequences']),('♢  Privacy & Security',['Session-only approval checks active','Encryption / masking: not implemented'])]:
            card=frame();layout=column(card,(20,18,20,18),11);layout.addWidget(label(heading,'section'))
            for line in lines:layout.addWidget(label(line,'muted'))
            layout.addStretch();bottom.addWidget(card,1)
        v.addLayout(bottom);v.addStretch();self.update_home_cards()

    def update_home_cards(self):
        self.home_count.setText(f'{self.manager.count()} approved window(s) · current session')
        while self.app_cards.count():
            item=self.app_cards.takeAt(0)
            if item.widget():item.widget().deleteLater()
        approvals=self.manager.snapshot()
        if not approvals:
            message=label('No windows approved. Choose an application to begin.','muted');self.app_cards.addWidget(message)
            add=QPushButton('+  Add App');add.clicked.connect(lambda:self.show_page('Applications'));self.app_cards.addWidget(add)
        else:
            for approval in approvals[:3]:self.app_cards.addWidget(ApprovedTile(approval,lambda:self.show_page('Applications')))
            if len(approvals)>3:self.app_cards.addWidget(label(f'+{len(approvals)-3} more','muted'))
            add=QPushButton('+');add.setFixedSize(47,47);add.setToolTip('Approve another application');add.clicked.connect(lambda:self.show_page('Applications'));self.app_cards.addWidget(add,alignment=Qt.AlignmentFlag.AlignVCenter)
        self.app_cards.addStretch()

    def build_applications(self):
        v=self.page('Applications');v.addWidget(label('Choose Applications','heading'))
        v.addWidget(label('Approve individual windows. Approval is temporary and does not start recording.','muted'))
        actions=QHBoxLayout();refresh=QPushButton('↻  Refresh Windows');refresh.setObjectName('primary');refresh.clicked.connect(self.refresh)
        approve=QPushButton('✓  Approve Selected');approve.clicked.connect(self.approve);actions.addWidget(refresh);actions.addWidget(approve);actions.addStretch();v.addLayout(actions)
        v.addWidget(label('Available windows','section'));self.available=QListWidget();self.available.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.available.setMinimumHeight(180);v.addWidget(self.available)
        controls=QHBoxLayout();controls.addWidget(label('Approved windows','section'));controls.addStretch()
        capture_btn=QPushButton('📷  Capture Screenshot');capture_btn.setObjectName('primary');capture_btn.clicked.connect(self.capture_selected);controls.addWidget(capture_btn);self.capture_button=capture_btn
        revoke=QPushButton('Revoke Selected');revoke.clicked.connect(self.revoke_selected);controls.addWidget(revoke)
        allbtn=QPushButton('Revoke All');allbtn.clicked.connect(self.revoke_all);controls.addWidget(allbtn);v.addLayout(controls)
        self.approved=QListWidget();self.approved.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.approved.setMinimumHeight(150);v.addWidget(self.approved)
        self.app_status=label('No windows approved.','muted');v.addWidget(self.app_status);v.addStretch();self.refresh()

    def placeholder(self,name,message):
        v=self.page(name);v.addWidget(label(name,'heading'));p=frame();x=column(p,(25,25,25,25))
        x.addWidget(label('Coming in a future phase','section'));x.addWidget(label(message,'muted'));v.addWidget(p);v.addStretch()

    def show_page(self,name):
        if name=='History':self.refresh_history()
        self.stack.setCurrentWidget(self.pages[name])
        for key,button in self.nav.items():button.setChecked(key==name)

    def build_history(self):
        v=self.page('History');v.addWidget(label('Recording History','heading'))
        v.addWidget(label('Local recordings only. Playback uses original saved PNG frames.','muted'))
        actions=QHBoxLayout();refresh=QPushButton('Refresh');refresh.clicked.connect(self.refresh_history);actions.addWidget(refresh)
        self.history_storage=label('');actions.addWidget(self.history_storage);actions.addStretch();v.addLayout(actions)
        self.history_list=QListWidget();self.history_list.setMinimumHeight(280);v.addWidget(self.history_list)
        actions=QHBoxLayout()
        for title,callback in [('Play / Review',self.play_history),('Process / Reprocess',self.process_history),('Review Keyframes',self.review_keyframes),('View Event Timeline',self.review_events),('Review Extracted Text',self.review_ocr),('Analyze with AI',self.analyze_with_ai),('Export MP4',self.export_history),('Open Folder',self.open_history_folder),('Delete Session',self.delete_history)]:
            b=QPushButton(title);b.clicked.connect(callback);actions.addWidget(b)
        v.addLayout(actions);self.processing_status=label('Frame processing: idle','muted');v.addWidget(self.processing_status);self.history_warning=label('','muted');v.addWidget(self.history_warning)
        v.addStretch();self.history_sessions=[];self.refresh_history()

    def refresh_history(self):
        root=Path(__file__).resolve().parent.parent/'recordings'
        sessions,warnings=list_sessions(root);self.history_sessions=sessions
        self.history_list.clear()
        for s in sessions:
            self.history_list.addItem(f'{s.title}  |  {s.started_at[:19]}  |  {len(s.frames)} frames  |  {s.duration_seconds:.0f}s  |  {s.status}')
        total=sum(s.bytes_used for s in sessions)
        self.history_storage.setText(f'{len(sessions)} sessions • {total/(1024*1024):.2f} MB')
        self.history_warning.setText('Some sessions could not be read: '+str(len(warnings)) if warnings else '')

    def _queue_processing(self, session_dir):
        path = Path(session_dir).resolve()
        if not path.is_dir() or path in self.processing_pending:
            return
        self.processing_pending.add(path)
        self.processing_queue.append(path)
        self._start_next_processing()

    def _start_next_processing(self):
        if self.processing_worker is not None or not self.processing_queue or self.workflow_closing:
            return
        path = self.processing_queue.pop(0)
        db_path = Path(__file__).resolve().parent.parent / 'memory' / 'screensense.db'
        worker = ProcessingWorker(path, db_path, self)
        self.processing_worker = worker
        self.processing_status.setText(f'Processing: {path.name} ({len(self.processing_queue)} waiting)')
        worker.completed.connect(self._processing_succeeded)
        worker.failed.connect(self._processing_failed)
        worker.finished.connect(self._processing_finished)
        worker.start()

    def _processing_succeeded(self, result):
        self.processing_notice = (f"Processed {result['session']}: "
                                  f"{result['frames']} frames, {result['keyframes']} keyframes, "
                                   f"{result['events']} visual events, {result['ocr_frames']} OCR frames")

    def _processing_failed(self, error):
        self.processing_notice = 'Processing failed: ' + error
        self.processing_errors.append(error)

    def _processing_finished(self):
        worker = self.processing_worker
        if worker is None:
            return
        self.processing_pending.discard(worker.session_dir.resolve())
        self.processing_worker = None
        worker.deleteLater()
        self.processing_status.setText(self.processing_notice or 'Frame processing: idle')
        self.refresh_history()
        self._start_next_processing()
        if self.workflow_closing:
            self.close()

    def process_history(self):
        session = self.selected_history()
        if session is None:
            return
        if self._session_recording(session.path):
            QMessageBox.warning(self, 'Recording active', 'Stop this session before processing.')
            return
        self._queue_processing(session.path)

    def _session_recording(self, session_path):
        # Only completed sessions are eligible; metadata validation also checks this.
        try:
            import json
            with (Path(session_path) / 'metadata.json').open(encoding='utf-8') as stream:
                return json.load(stream).get('status') == 'recording'
        except (OSError, ValueError):
            return True

    def review_keyframes(self):
        session = self.selected_history()
        if session is None:
            return
        try:
            paths = read_selected_keyframes(session.path)
        except Exception as exc:
            QMessageBox.warning(self, 'Keyframes unavailable', str(exc));return
        if not paths:
            QMessageBox.information(self, 'No keyframes', 'No selected keyframes in this session.');return
        # Use the existing original-PNG viewer with a filtered frame list.
        from types import SimpleNamespace
        view = SimpleNamespace(title=session.title + ' — Keyframes', frames=paths,
                               interval_seconds=session.interval_seconds)
        SessionViewer(view, self).exec()

    def review_events(self):
        session = self.selected_history()
        if session is None:
            return
        try:
            events = read_temporal_events(session.path)
        except FileNotFoundError:
            QMessageBox.information(self, 'Events not processed',
                'Select Process / Reprocess first to generate this session’s event timeline.')
            return
        except Exception as exc:
            QMessageBox.warning(self, 'Event timeline unavailable', str(exc))
            return
        EventTimelineDialog(session, events, self).exec()

    def review_ocr(self):
        session = self.selected_history()
        if session is None:
            return
        try:
            entries = read_ocr_index(session.path)
        except FileNotFoundError:
            QMessageBox.information(self, 'OCR not processed',
                'Select Process / Reprocess to generate local OCR for this session.')
            return
        except Exception as exc:
            QMessageBox.warning(self, 'OCR unavailable', str(exc))
            return
        OCRReviewDialog(session, entries, self).exec()

    
    def find_causal_frame(self):

        if (
            self.ai_worker is not None
            or self.live_evidence_worker is not None
        ):
            return

        active = [
            (hwnd, job["coordinator"])
            for hwnd, job in self.window_jobs.items()
            if (
                job["coordinator"].status()["state"]
                == "recording"
                and self.manager.is_authorized(hwnd)
            )
        ]

        if len(active) != 1:

            QMessageBox.information(
                self.floating_assistant,
                "Recording required",
                "Keep exactly one approved window "
                "recording for automatic investigation.",
            )

            return

        hwnd, coordinator = active[0]

        with coordinator._lock:

            recorder = coordinator._recorders.get(
                hwnd
            )

        if (
            recorder is None
            or recorder.session_dir is None
            or not recorder._still_authorized()
        ):

            QMessageBox.warning(
                self.floating_assistant,
                "Recording unavailable",
                "The current recording is not authorized.",
            )

            return

        current_session = Path(
            recorder.session_dir
        ).resolve()

        root = current_session.parent

        question = (
            self.floating_assistant
            .question_input
            .toPlainText()
            .strip()
        )

        if not question:

            question = (
                "Where did I make the mistake? "
                "What should I have done instead?"
            )

        approved_history = []

        try:

            sessions, warnings = list_sessions(root)

            historical_sessions = [
                session
                for session in sessions
                if (
                    session.path.resolve()
                    != current_session
                    and session.frames
                    and session.ended_at
                    and session.status != "recording"
                )
            ]

            if historical_sessions:

                dialog = HistoricalScopeDialog(
                    historical_sessions,
                    self.floating_assistant,
                )

                if (
                    dialog.exec()
                    != QDialog.DialogCode.Accepted
                ):
                    return

                approved_history = (
                    dialog.approved_sessions
                )

        except Exception as exc:

            QMessageBox.warning(
                self.floating_assistant,
                "Historical memory unavailable",
                str(exc),
            )

            return

        if (
            not self.manager.is_authorized(hwnd)
            or not recorder._still_authorized()
        ):
            return

        self.floating_assistant.causal_preview.clear()

        self.floating_assistant.causal_preview.hide()

        self.floating_assistant.clear_explanation()

        self.floating_assistant.set_request_state(
            True,
            "Investigating authorized recordings locally...",
        )

        worker = CausalWorker(
            coordinator,
            hwnd,
            question,
            self,
            historical_sessions=approved_history,
        )

        self.live_evidence_worker = worker

        worker.completed.connect(
            lambda result: self.causal_ready(
                hwnd,
                question,
                result,
            )
        )

        worker.failed.connect(
            self.live_evidence_failed
        )

        worker.finished.connect(
            self.live_evidence_finished
        )

        worker.start() 

    def causal_ready(self, hwnd, question, result):
        try:
            review(self,hwnd,question,result)
        except Exception as exc:
            QMessageBox.warning(self.floating_assistant,'Historical investigation failed',str(exc))
        finally:
            if self.ai_worker is None:
                self.floating_assistant.set_request_state(False,'Ready · Evidence approval required')

    def browse_historical_frame(self):
        """Explicit local session selection, then review one original frame."""
        from datetime import datetime, timedelta, timezone
        from PySide6.QtWidgets import QInputDialog
        if self.ai_worker is not None or self.live_evidence_worker is not None:
            return
        parent = self.floating_assistant
        root = Path(__file__).resolve().parent.parent / 'recordings'
        try:
            sessions, warnings = list_sessions(root)
            # Active recordings require current window authorization.
            active = {}
            for hwnd, job in self.window_jobs.items():
                coordinator = job['coordinator']
                with coordinator._lock:
                    recorder = coordinator._recorders.get(hwnd)
                if recorder and recorder.session_dir and self.manager.is_authorized(hwnd) and recorder._still_authorized():
                    active[Path(recorder.session_dir).resolve()] = recorder
            sessions = [s for s in sessions if s.frames and (s.status != 'recording' or s.path.resolve() in active)]
            if not sessions:
                QMessageBox.information(parent, 'History', 'No eligible recorded frames.')
                return
            names = [f'{s.title} | {s.started_at} | {s.path.name}' for s in sessions]
            name, ok = QInputDialog.getItem(parent, 'Historical evidence', 'Select recording:', names, 0, False)
            if not ok:
                return
            session = sessions[names.index(name)]
            minutes, ok = QInputDialog.getDouble(parent, 'Historical evidence', 'Minutes before now:', 1, 0, 525600, 2)
            if not ok:
                return
            target = datetime.now(timezone.utc) - timedelta(minutes=minutes)
            candidates = frames_at(session.path, root, target)
            if not candidates:
                raise ValueError('No timestamped original frames available.')
            candidates = candidates[:30]
            labels = [f'{stamp.astimezone().isoformat(timespec="seconds")} | {path.name} | {abs((stamp-target).total_seconds()):.1f}s from target' for stamp, path in candidates]
            choice, ok = QInputDialog.getItem(parent, 'Choose original frame', 'Nearest captured frames (actual timestamps):', labels, 0, False)
            if not ok:
                return
            stamp, path = candidates[labels.index(choice)]
            def authorized():
                if session.status != 'recording':
                    return True
                recorder = active.get(session.path.resolve())
                return recorder is not None and recorder._still_authorized() and not recorder.stop_event.is_set()
            if not authorized():
                raise ValueError('Window authorization expired.')
            text = ''
            try:
                index = session.path / 'ocr_index.json'
                if index.is_file() and not index.is_symlink():
                    text = next((e['text'] for e in read_ocr_index(session.path) if Path(e['frame']).resolve() == path.resolve()), '')
            except (OSError, ValueError, KeyError):
                pass
            dialog = AIConsentDialog(path, text, parent)
            dialog.setWindowTitle('Historical frame | ' + stamp.astimezone().isoformat(timespec='seconds'))
            dialog.screenshot_option.setChecked(True)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.approved_evidence is None:
                return
            if not authorized():
                raise ValueError('Window authorization expired.')
            question = parent.question_input.toPlainText().strip() or 'Explain this historical screenshot and any visible error.'
            if len(question) > 2000:
                raise ValueError('Question exceeds 2000 characters.')
            question = f'Historical frame captured at {stamp.isoformat()}. ' + question
            if len(question) > 2000:
                raise ValueError('Question exceeds 2000 characters with timestamp.')
            self.start_ai_analysis(dialog.approved_evidence, question=question, chat=True)
        except Exception as exc:
            QMessageBox.warning(parent, 'Historical evidence unavailable', str(exc))

    def analyze_with_ai(self):
        """Review selected recording evidence locally before AI analysis."""
        session = self.selected_history()
        if session is None:
            return

        try:
            keyframes = read_selected_keyframes(session.path)
        except Exception as exc:
            QMessageBox.warning(self, "Keyframes unavailable", str(exc))
            return

        if not keyframes:
            QMessageBox.information(
            self,
            "No keyframes",
            "Process / Reprocess this recording to generate keyframes."
             )

        try:
            entries = read_ocr_index(session.path)
        except FileNotFoundError:
         QMessageBox.information(
        self,
        "OCR not processed",
        "Process / Reprocess this recording to generate OCR text."
         )
         return
        except Exception as exc:
            QMessageBox.warning(self, "OCR unavailable", str(exc))
            return

        # Initial implementation: one original keyframe.
        screenshot_path = keyframes[0]

        # OCR may contain text from several different frames.
        # Do not imply that all OCR belongs to the selected screenshot.
        ocr_sections = []

        for index, entry in enumerate(entries, start=1):
            extracted_text = str(entry.get("text", "")).strip()

            if extracted_text:
                frame_number = entry.get("frame", "unknown")
                ocr_sections.append(
                    f"[OCR entry {index} | Frame {frame_number}]\n"
                    f"{extracted_text}"
                )

        ocr_text = "\n\n".join(ocr_sections)

        dialog = AIConsentDialog(
            screenshot_path=screenshot_path,
            ocr_text=ocr_text,
            parent=self
        )

        from PySide6.QtWidgets import QDialog

        if dialog.exec() == QDialog.DialogCode.Accepted:
            evidence = dialog.approved_evidence

            if evidence is None:
                return

            self.start_ai_analysis(evidence)

    def analyze_live(self, question=None, chat=False):
        """Analyze recent evidence without stopping recording."""
        if question is not None and (not isinstance(question, str) or
                                     not question.strip() or len(question) > 2000):
            QMessageBox.warning(self.ai_dialog_parent(), "Invalid question", "Use 1 to 2000 characters.")
            return

        if self.live_evidence_worker is not None:
            QMessageBox.information(
                self.ai_dialog_parent(),
                "Live analysis",
                "Evidence preparation is already running.",
            )
            return

        if self.ai_worker is not None:
            QMessageBox.information(
                self.ai_dialog_parent(),
                "AI busy",
                "Wait for the current AI analysis to finish.",
            )
            return

        active = []

        for hwnd, job in self.window_jobs.items():
            coordinator = job["coordinator"]
            status = coordinator.status()["state"]

            if status == "recording" and self.manager.is_authorized(hwnd):
                active.append((hwnd, coordinator))

        if not active:
            QMessageBox.information(
                self.ai_dialog_parent(),
                "No active recording",
                "Start recording an approved window first.",
            )
            return

        if len(active) != 1:
            QMessageBox.information(
                self.ai_dialog_parent(),
                "Select one window",
                "This first live AI version supports exactly one "
                "actively recording window.",
            )
            return

        self.pending_ai_chat = chat
        self.pending_ai_question = question
        self.floating_assistant.set_request_state(True, "Preparing evidence for review...")
        hwnd, coordinator = active[0]

        self.live_evidence_worker = LiveEvidenceWorker(
            coordinator,
            hwnd,
            self,
        )

        self.live_evidence_worker.completed.connect(
            lambda evidence, h=hwnd: self.live_evidence_ready(h, evidence)
        )
        self.live_evidence_worker.failed.connect(
            self.live_evidence_failed
        )
        self.live_evidence_worker.finished.connect(
            self.live_evidence_finished
        )

        self.live_evidence_worker.start()


    def live_evidence_ready(self, hwnd, evidence):
        if not self.manager.is_authorized(hwnd):
            QMessageBox.warning(
                self.ai_dialog_parent(),
                "Authorization expired",
                "The selected window is no longer approved.",
            )
            self._reset_pending_chat("Authorization expired. No request sent.")
            return

        dialog = AIConsentDialog(
            screenshot_path=evidence["screenshot_path"],
            ocr_text=evidence["ocr_text"],
            parent=self.ai_dialog_parent(),
        )

        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.approved_evidence is not None:
            self.start_ai_analysis(dialog.approved_evidence,
                question=self.pending_ai_question, chat=self.pending_ai_chat)
        else:
            self._reset_pending_chat("Evidence approval cancelled. Nothing sent.")


    def _reset_pending_chat(self, status="Ready"):
        self.pending_ai_chat = False
        self.pending_ai_question = None
        self.floating_assistant.set_request_state(False, status)

    def live_evidence_failed(self, message):
        self._reset_pending_chat("Evidence preparation failed. Retry when ready.")
        QMessageBox.warning(
            self,
            "Live evidence unavailable",
            message,
        )


    def live_evidence_finished(self):
        worker = self.live_evidence_worker
        self.live_evidence_worker = None

        if worker is not None:
            worker.deleteLater()

    def start_ai_analysis(self, evidence, question=None, chat=False):
        """Start one offline AI test after explicit approval."""

        if self.ai_worker is not None:
            QMessageBox.information(
                self.ai_dialog_parent(),
                "Analysis in progress",
                "Please wait for the current analysis to finish."
            )
            return

        try:
            validated = validate_approved_evidence(evidence)
        except AIRequestValidationError as exc:
            QMessageBox.warning(
                self.ai_dialog_parent(),
                "Evidence validation failed",
                str(exc)
            )
            self._reset_pending_chat("Evidence validation failed. Nothing sent.")
            return

        self.active_ai_question = (question or
            "Explain the problem shown in this evidence and suggest fixes.")
        self.pending_ai_chat = False
        self.pending_ai_question = None
        self.active_ai_chat = chat
        self.active_ai_history = list(self.chat_history_data[-12:]) if chat else []
        if chat:
            notice = (
                "The next request will send the evidence you just approved "
                f"and your question to {provider_label()}."
            )
            if self.active_ai_history:
                notice += (
                    "\n\nIt will also send up to 12 previous chat messages "
                    "(questions and AI replies), which may contain earlier "
                    "screen details."
                )
            notice += "\n\nQuestion:\n" + self.active_ai_question[:500]
            choice = QMessageBox.question(
                self.ai_dialog_parent(), "Confirm AI chat request", notice,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice != QMessageBox.StandardButton.Yes:
                self._reset_pending_chat("AI request cancelled. No request sent.")
                return
        self.ai_last_status = "Ready · New evidence approval required"
        self.floating_assistant.set_request_state(True, "Waiting for AI response...")
        self.ai_worker = AIAnalysisWorker(validated, self,
            question=self.active_ai_question,
            history=self.active_ai_history)

        self.ai_worker.completed.connect(self.ai_analysis_completed)
        self.ai_worker.failed.connect(self.ai_analysis_failed)
        self.ai_worker.finished.connect(self.ai_analysis_finished)

        self.processing_status.setText(
            f"AI analysis: contacting {provider_label()}..."
        )

        self.ai_worker.start()

    def ai_analysis_completed(self, explanation):
        self.ai_last_status = "Answer received · New evidence approval required"
        self.processing_status.setText(
            "AI analysis: completed"
        )
        if self.active_ai_chat:
            self.chat_history_data.append({"role": "user", "content": self.active_ai_question})
            self.chat_history_data.append({"role": "assistant", "content": explanation[:4000]})
            self.chat_history_data = self.chat_history_data[-12:]
            self.floating_assistant.append_message("You", self.active_ai_question)
            self.floating_assistant.append_message("ScreenSense", explanation)
            if self.floating_assistant.question_input.toPlainText().strip() == self.active_ai_question:
                self.floating_assistant.question_input.clear()
            if self.floating_assistant.expanded:
                self.show_floating_assistant()
        else:
            AIResultDialog(explanation, self).exec()

    def ai_analysis_failed(self, message):
        self.ai_last_status = "Request failed · Question preserved · Retry available"
        self.processing_status.setText(
            "AI analysis: failed"
        )
        QMessageBox.warning(
            self.ai_dialog_parent(),
            "AI analysis failed",
            message
        )

    def ai_analysis_finished(self):
        worker = self.ai_worker
        self.ai_worker = None

        if worker is not None:
            worker.deleteLater()
        self.active_ai_history = []
        self.active_ai_question = None
        self.active_ai_chat = False
        self.floating_assistant.set_request_state(False, self.ai_last_status)

    def clear_chat(self):
        if self.ai_worker is not None or self.live_evidence_worker is not None:
            QMessageBox.information(self, "AI busy", "Wait until the current request finishes.")
            return
        self.floating_assistant.causal_preview.clear()
        self.floating_assistant.causal_preview.hide()
        self.floating_assistant.clear_explanation()
        self.chat_history_data = []
        self.active_ai_history = []
        self.pending_ai_question = None
        self.pending_ai_chat = False
        self.floating_assistant.set_request_state(False, "Chat cleared · No prior context will be sent")
        self.floating_assistant.chat_history.setPlainText(
            "Chat cleared. Ask about your approved recording.\n")
        self.floating_assistant.question_input.clear()

    def selected_history(self):
        index=self.history_list.currentRow()
        if index<0 or index>=len(self.history_sessions):
            QMessageBox.information(self,'Select a recording','Select a recording session first.');return None
        return self.history_sessions[index]

    def play_history(self):
        s=self.selected_history()
        if s:SessionViewer(s,self).exec()

    def open_history_folder(self):
        s=self.selected_history()
        if s:
            open_in_file_manager(s.path)

    def delete_history(self):
        s=self.selected_history()
        if not s:return
        if self._workflow_active() or s.path.resolve() in self.processing_pending:
            QMessageBox.warning(self,'Recording or processing active','Wait for recording and processing before deleting this session.');return
        if QMessageBox.question(self,'Delete recording',f'Permanently delete {s.path.name} and its original frames?')!=QMessageBox.StandardButton.Yes:return
        try:delete_session(s.path,Path(__file__).resolve().parent.parent/'recordings')
        except Exception as exc:QMessageBox.warning(self,'Delete failed',str(exc))
        self.refresh_history()

    def export_history(self):
        s=self.selected_history()
        if not s:return
        if self.export_worker is not None:
            QMessageBox.information(self,'Export active','Wait for the current export to finish.');return
        if self._workflow_active():
            QMessageBox.warning(self,'Recording active','Stop this recording before exporting it.');return
        path,_=QFileDialog.getSaveFileName(self,'Export MP4',str(s.path.parent/(s.path.name+'.mp4')),'MP4 Video (*.mp4)')
        if not path:return
        if not path.lower().endswith('.mp4'):path+='.mp4'
        self.export_worker=ExportWorker(s,Path(path),self)
        self.export_worker.completed.connect(lambda p:QMessageBox.information(self,'Export complete','Saved MP4: '+p))
        self.export_worker.failed.connect(lambda e:QMessageBox.warning(self,'Export failed',e+'\nInstall FFmpeg and ensure ffmpeg is on PATH.'))
        self.export_worker.finished.connect(self.export_finished)
        self.export_worker.start()

    def export_finished(self):
        worker=self.export_worker;self.export_worker=None
        if worker:worker.deleteLater()

    def refresh(self):
        self.available.clear();self.discovered=[]
        try:self.discovered=discover_windows()
        except Exception as exc:self.app_status.setText('Window discovery failed: '+str(exc));return
        for w in self.discovered:
            item=QListWidgetItem(f"{w['title']}  ·  PID {w['pid']}")
            icon=icon_for_pid(w['pid'])
            if not icon.isNull():item.setIcon(icon)
            item.setData(Qt.ItemDataRole.UserRole,w);self.available.addItem(item)
        self.update_approvals()

    def approve(self):
        items=self.available.selectedItems()
        if not items:QMessageBox.information(self,'Select windows','Choose one or more windows first.');return
        success=sum(bool(self.manager.approve(item.data(Qt.ItemDataRole.UserRole))) for item in items)
        self.update_approvals()
        self.app_status.setText(f'{success} of {len(items)} window(s) approved for this session.')

    def update_approvals(self):
        self.approved.clear()
        for a in self.manager.snapshot():
            item=QListWidgetItem(f'{a.title}  ·  PID {a.pid}')
            icon=icon_for_pid(a.pid)
            if not icon.isNull():item.setIcon(icon)
            item.setData(Qt.ItemDataRole.UserRole,a.hwnd);self.approved.addItem(item)
        self.update_home_cards()
        if hasattr(self, 'live_windows'):self.poll_workflow()
        if self.manager.count()==0:self.app_status.setText('No windows approved.')

    def capture_selected(self):
        if self.capture_worker is not None:
            QMessageBox.information(self, 'Capture running', 'Wait for the current screenshot to finish.')
            return
        item = self.approved.currentItem()
        if item is None:
            QMessageBox.information(self, 'Select an approved window',
                                    'Select a window under Approved windows first.')
            return
        hwnd = item.data(Qt.ItemDataRole.UserRole)
        if not self.manager.is_authorized(hwnd):
            self.update_approvals()
            QMessageBox.warning(self, 'Capture denied', 'Window approval is no longer valid.')
            return
        approval = next((a for a in self.manager.snapshot() if a.hwnd == hwnd), None)
        if approval is None:
            return
        answer = QMessageBox.question(self, 'Capture approved window',
            f'Capture one screenshot of this approved window?\n\n{approval.title}\n\n'
            'Only this window will be requested. No desktop capture fallback.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        output_dir = Path(__file__).resolve().parent.parent / 'captures'
        self.capture_worker = CaptureWorker(self.manager, hwnd, output_dir, self)
        self.capture_worker.completed.connect(self.capture_succeeded)
        self.capture_worker.failed.connect(self.capture_failed)
        self.capture_worker.finished.connect(self.capture_finished)
        self.capture_button.setEnabled(False)
        self.app_status.setText('Capturing one approved window…')
        self.capture_worker.start()

    def capture_succeeded(self, image_path):
        self.app_status.setText('Screenshot saved: ' + image_path)
        ScreenshotPreview(image_path, self).exec()

    def capture_failed(self, message):
        self.app_status.setText('Capture failed: ' + message)
        QMessageBox.warning(self, 'Screenshot not captured', message)

    def capture_finished(self):
        worker = self.capture_worker
        self.capture_worker = None
        self.capture_button.setEnabled(True)
        if worker is not None:
            worker.deleteLater()
        if self.closing_after_capture:
            self.close()

    def open_recordings_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        folder=Path(__file__).resolve().parent.parent/'recordings'
        folder.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _workflow_active(self):
        return any(job['state'] in ('starting', 'recording', 'paused', 'stopping', 'shutdown_incomplete')
                   for job in self.window_jobs.values())

    def _approved_target(self, hwnd):
        if not self.manager.is_authorized(hwnd):
            return None
        return next((a for a in self.manager.snapshot() if a.hwnd == hwnd), None)

    def _confirm_targets(self, approvals):
        if not approvals:
            return False
        names = '\n'.join(f'• {a.title} (PID {a.pid})' for a in approvals)
        answer = QMessageBox.question(
            self, 'Explicit recording consent',
            f'Start recording these {len(approvals)} approved windows?\n\n{names}\n\n'
            'Original PNG frames are saved locally, at 1 FPS, up to 300 per session.\n'
            'No audio, cloud upload, or desktop capture fallback.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def start_recording(self):
        if self.capture_worker is not None or self.workflow_closing:
            QMessageBox.information(self, 'Busy', 'Wait for the current capture to finish.');return
        approvals = self.manager.snapshot()
        if not approvals:
            QMessageBox.information(self, 'Approval required', 'Approve a window on the Applications page first.');return
        dialog = QDialog(self);dialog.setWindowTitle('Select windows to start / restart');dialog.setStyleSheet(CSS)
        layout = QVBoxLayout(dialog);layout.addWidget(label('Select one or more approved windows:', 'section'))
        choices = QListWidget();choices.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for approval in approvals:
            job = self.window_jobs.get(approval.hwnd)
            state = job['state'] if job else 'not recording'
            item = QListWidgetItem(f'{approval.title} · {state} · PID {approval.pid}')
            item.setData(Qt.ItemDataRole.UserRole, approval.hwnd);choices.addItem(item)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:return
        hwnds = [item.data(Qt.ItemDataRole.UserRole) for item in choices.selectedItems()]
        if not hwnds:
            QMessageBox.information(self, 'No selection', 'Select at least one window.');return
        busy = [hwnd for hwnd in hwnds if hwnd in self.window_jobs]
        if busy:
            QMessageBox.warning(self, 'Already recording',
                                'Some selected windows already have an active or stopping session.\n'
                                'Wait for those sessions to finish, or choose other windows.');return
        selected = [self._approved_target(hwnd) for hwnd in hwnds]
        if any(a is None for a in selected):
            self.update_approvals();QMessageBox.warning(self, 'Denied', 'Window approval expired.');return
        if not self._confirm_targets(selected):return
        for approval in selected:
            self._launch_window(approval)
        self.poll_workflow()

    def _launch_window(self, approval):
        hwnd = approval.hwnd
        if hwnd in self.window_jobs or not self._approved_target(hwnd):return
        root = Path(__file__).resolve().parent.parent / 'recordings'
        coordinator = MultiWindowCoordinator(self.manager, root=root)
        worker = WorkflowStartWorker(coordinator, [hwnd], self)
        job = {'coordinator': coordinator, 'start_worker': worker, 'stop_worker': None,
               'state': 'starting', 'title': approval.title, 'error': None}
        self.window_jobs[hwnd] = job
        worker.completed.connect(lambda workflow_id, h=hwnd: self._started_window(h, workflow_id))
        worker.failed.connect(lambda error, h=hwnd: self._failed_window(h, error))
        worker.finished.connect(lambda h=hwnd: self._start_worker_finished(h))
        worker.start()

    def _started_window(self, hwnd, workflow_id):
        job = self.window_jobs.get(hwnd)
        if job:
            stop_requested = job['state'] == 'stopping'
            if not stop_requested:job['state'] = job['coordinator'].status()['state']
            if self.workflow_closing or stop_requested or not self.manager.is_authorized(hwnd):self._stop_window(hwnd)
        self.poll_workflow()

    def _failed_window(self, hwnd, error):
        job = self.window_jobs.get(hwnd)
        if job:job['error'] = error
        self.recording_detail.setText(f'Recording error: {error}')
        self.poll_workflow()

    def _start_worker_finished(self, hwnd):
        job = self.window_jobs.get(hwnd)
        if not job:return
        worker = job['start_worker'];job['start_worker'] = None
        if worker:worker.deleteLater()
        state = job['coordinator'].status()['state']
        if self.workflow_closing or job['state'] == 'stopping' or not self.manager.is_authorized(hwnd):
            if state not in ('idle', 'completed', 'completed_with_errors'):self._stop_window(hwnd)
        self.poll_workflow()

    def _stop_window(self, hwnd):
        job = self.window_jobs.get(hwnd)
        if not job or job['stop_worker'] is not None:return
        # A startup worker must finish before Stop begins, preventing a start/stop race.
        if job['start_worker'] is not None:
            job['state'] = 'stopping';return
        state = job['coordinator'].status()['state']
        if state in ('idle', 'completed', 'completed_with_errors'):
            self.poll_workflow();return
        job['state'] = 'stopping'
        worker = WorkflowStopWorker(job['coordinator'], self);job['stop_worker'] = worker
        worker.completed.connect(lambda finished, h=hwnd: self._stopped_window(h, finished))
        worker.failed.connect(lambda error, h=hwnd: self._failed_window(h, error))
        worker.finished.connect(lambda h=hwnd: self._stop_worker_finished(h))
        worker.start()

    def _stopped_window(self, hwnd, finished):
        job = self.window_jobs.get(hwnd)
        if job and not finished:job['state'] = 'shutdown_incomplete'

    def _stop_worker_finished(self, hwnd):
        job = self.window_jobs.get(hwnd)
        if not job:return
        worker = job['stop_worker'];job['stop_worker'] = None
        if worker:worker.deleteLater()
        self.poll_workflow()
        if self.workflow_closing:self.close()

    def _selected_live_hwnd(self):
        item = self.live_windows.currentItem()
        if item is None:
            QMessageBox.information(self, 'Select a window', 'Select a window in Individual Window Controls first.')
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def start_selected_window(self):
        hwnd = self._selected_live_hwnd()
        if hwnd is None:return
        if hwnd in self.window_jobs:
            QMessageBox.information(self, 'Recording exists', 'Stop this window and wait for it to finish before restarting.');return
        approval = self._approved_target(hwnd)
        if approval is None:
            QMessageBox.warning(self, 'Approval required', 'This window is no longer approved.');return
        if self._confirm_targets([approval]):self._launch_window(approval);self.poll_workflow()

    def pause_selected_window(self):
        self._control_selected_window('pause')

    def resume_selected_window(self):
        self._control_selected_window('resume')

    def _control_selected_window(self, action):
        hwnd = self._selected_live_hwnd()
        if hwnd is None:return
        job = self.window_jobs.get(hwnd)
        if not job:return
        state = job['coordinator'].status()['state']
        if (action == 'pause' and state != 'recording') or (action == 'resume' and state != 'paused'):return
        try:getattr(job['coordinator'], action)()
        except Exception as exc:QMessageBox.warning(self, 'Control failed', str(exc))
        self.poll_workflow()

    def stop_selected_window(self):
        hwnd = self._selected_live_hwnd()
        if hwnd is not None:self._stop_window(hwnd);self.poll_workflow()

    def toggle_pause(self):
        active = [job for job in self.window_jobs.values() if job['coordinator'].status()['state'] in ('recording','paused')]
        if not active:return
        action = 'resume' if all(job['coordinator'].status()['state'] == 'paused' for job in active) else 'pause'
        for job in active:
            try:getattr(job['coordinator'], action)()
            except Exception as exc:job['error'] = str(exc)
        self.poll_workflow()

    def stop_recording(self):
        for hwnd in list(self.window_jobs):self._stop_window(hwnd)
        self.poll_workflow()

    def poll_workflow(self):
        # Refresh the list without losing the user's current selection.
        selected = self.live_windows.currentItem()
        selected_hwnd = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        self.live_windows.clear()
        for approval in self.manager.snapshot():
            job = self.window_jobs.get(approval.hwnd)
            state = job['state'] if job else 'ready'
            if job and job['start_worker'] is None and job['stop_worker'] is None:
                state = job['coordinator'].status()['state']
                job['state'] = state
            item = QListWidgetItem(f'{approval.title}  |  {state}')
            item.setData(Qt.ItemDataRole.UserRole, approval.hwnd)
            self.live_windows.addItem(item)
            if approval.hwnd == selected_hwnd:self.live_windows.setCurrentItem(item)
        # Keep completed workflows only after all their QThreads have ended.
        for hwnd, job in list(self.window_jobs.items()):
            state = job['coordinator'].status()['state']
            if (state in ('completed', 'completed_with_errors', 'idle')
                    and job['start_worker'] is None and job['stop_worker'] is None):
                # Queue only sessions with finalized metadata, never active captures.
                try:
                    info = job['coordinator'].status()
                    for entry in info.get('results', {}).values():
                        candidate = entry.get('session_dir') or entry.get('session')
                        if candidate and not self._session_recording(candidate):
                            self._queue_processing(candidate)
                except (TypeError, AttributeError):
                    pass
                del self.window_jobs[hwnd]
        active = list(self.window_jobs.values())
        paused = sum(job['coordinator'].status()['state'] == 'paused' for job in active)
        self.start_record_button.setEnabled(not self.workflow_closing)
        self.pause_button.setEnabled(any(job['coordinator'].status()['state'] in ('recording','paused') for job in active))
        self.pause_button.setText('Resume All' if active and paused == len(active) else 'Pause All')
        self.stop_button.setEnabled(bool(active))
        self.recording_status.setText(f'●   {len(active)} Active Window Session(s)' if active else '●   Not Recording')
        if active:self.recording_detail.setText(' | '.join(f"{job['title']}: {job['state']}" for job in active)[:350])
        if self.workflow_closing and not active and self.capture_worker is None:self.close()

    def finish_workflow(self):
        self.poll_workflow()

    def revoke_selected(self):
        items = self.approved.selectedItems()
        for item in items:
            hwnd = item.data(Qt.ItemDataRole.UserRole)
            self.manager.revoke(hwnd)
            self._stop_window(hwnd)
        self.update_approvals();self.poll_workflow()

    def revoke_all(self):
        self.manager.revoke_all()
        self.stop_recording()
        self.update_approvals()

    def revalidate(self):
        revoked = self.manager.revalidate()
        if revoked:
            for item in revoked:
                hwnd = item.hwnd if hasattr(item, 'hwnd') else item
                self._stop_window(hwnd)
            self.update_approvals()
            self.app_status.setText(f'{len(revoked)} invalid approval(s) revoked automatically.')
        self.poll_workflow()

    def closeEvent(self, event):
        if (
            not self._exit_requested
            and QSystemTrayIcon.isSystemTrayAvailable()
        ):
            self.hide()
            event.ignore()
            return
        

        if (
            self.live_evidence_worker is not None
            and self.live_evidence_worker.isRunning()
        ):
            QMessageBox.information(
                self,
                "Live evidence in progress",
                "Wait for live evidence preparation to finish.",
            )
            event.ignore()
            return

        if self.ai_worker is not None and self.ai_worker.isRunning():
            QMessageBox.information(
                self,
                "AI analysis in progress",
                "Wait for AI analysis to finish.",
            )
            event.ignore()
            return

        if self.processing_worker is not None and self.processing_worker.isRunning():
            self.workflow_closing = True
            QMessageBox.information(
                self,
                "Processing in progress",
                "Wait for frame processing to finish before closing ScreenSense.",
            )
            event.ignore()
            return

        if self.export_worker is not None and self.export_worker.isRunning():
            QMessageBox.information(
                self,
                "Export in progress",
                "Wait for MP4 export before closing ScreenSense.",
            )
            event.ignore()
            return

        capture_busy = (
            self.capture_worker is not None
            and self.capture_worker.isRunning()
        )

        if capture_busy or self.window_jobs:
            self.workflow_closing = True
            self.manager.revoke_all()
            self.stop_recording()
            event.ignore()
            return

        if hasattr(self, "floating_assistant"):
            self.floating_assistant.hide()
            self.floating_assistant.deleteLater()
        self.unregister_global_shortcut()

        self.timer.stop()
        self.job_timer.stop()
        self.manager.revoke_all()

        if hasattr(self, "tray_icon"):
            self.tray_icon.hide()

        QApplication.instance().quit()
        event.accept()

    def setup_system_tray(self):
        self.tray_icon = QSystemTrayIcon(self)

        icon = self.style().standardIcon(
            QStyle.StandardPixmap.SP_ComputerIcon
        )
        self.tray_icon.setIcon(icon)
        self.setWindowIcon(icon)

        menu = QMenu(self)

        show_action = QAction("Open ScreenSense", self)
        show_action.triggered.connect(self.restore_from_tray)
        menu.addAction(show_action)

        ask_action = QAction("Ask AI While Recording", self)
        ask_action.triggered.connect(self.restore_and_analyze)
        menu.addAction(ask_action)

        floating_action = QAction("Open Floating Assistant", self)
        floating_action.triggered.connect(
            self.show_floating_assistant
        )
        menu.addAction(floating_action)

        menu.addSeparator()

        exit_action = QAction("Exit ScreenSense", self)
        exit_action.triggered.connect(self.exit_from_tray)
        menu.addAction(exit_action)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self.tray_activated)
        self.tray_icon.show()
    
    def register_global_shortcut(self):
        self.hotkey_id = 1001
        self.hotkey_registered = False
        self.hotkey_hwnd = None

        if sys.platform != "win32":
            # macOS: no global hotkey (it would need Accessibility access);
            # the menu-bar icon and floating assistant remain available.
            return

        import ctypes

        MOD_ALT = 0x0001
        MOD_CONTROL = 0x0002
        MOD_NOREPEAT = 0x4000
        VK_SPACE = 0x20

        self.hotkey_hwnd = int(self.winId())

        success = ctypes.windll.user32.RegisterHotKey(
            self.hotkey_hwnd,
            self.hotkey_id,
            MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
            VK_SPACE
        )

        self.hotkey_registered = bool(success)

        if not success:
            QMessageBox.warning(
                self,
                "Shortcut unavailable",
                "Ctrl + Alt + Space could not be registered. "
                "It may already be in use."
            )


    
    def nativeEvent(self, event_type, message):
        if (
            sys.platform == "win32"
            and event_type == b"windows_generic_MSG"
            and getattr(self, "hotkey_registered", False)
        ):
            import ctypes.wintypes

            msg = ctypes.wintypes.MSG.from_address(
                int(message)
            )

            WM_HOTKEY = 0x0312

            if (
                msg.message == WM_HOTKEY
                and msg.wParam == self.hotkey_id
            ):
                if QApplication.activeModalWidget() is None:
                    self.floating_assistant.toggle()
                return True, 0

        return super().nativeEvent(event_type, message)

    def unregister_global_shortcut(self):
        if (
            sys.platform == "win32"
            and getattr(self, "hotkey_registered", False)
        ):
            import ctypes

            ctypes.windll.user32.UnregisterHotKey(
                self.hotkey_hwnd,
                self.hotkey_id
            )
            self.hotkey_registered = False
    def ai_dialog_parent(self):
        # Keep modal AI dialogs owned by the visible assistant, not a hidden dashboard.
        if self.floating_assistant.isVisible():
            return self.floating_assistant
        return self

    def show_floating_assistant(self):
        modal = QApplication.activeModalWidget()
        if modal is not None:
            modal.raise_()
            modal.activateWindow()
            return
        self.floating_assistant.expand()

    def restore_from_tray(self):
        modal = QApplication.activeModalWidget()
        if modal is not None:
            modal.raise_()
            modal.activateWindow()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def restore_and_analyze(self):
        self.restore_from_tray()
        self.analyze_live()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.restore_from_tray()

    def exit_from_tray(self):
        self._exit_requested = True
        self.close()

def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setQuitOnLastWindowClosed(False)

    window = ScreenSense()
    window.show()

    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
