"""Consent-bound, one-frame window capture prototype (Windows and macOS).

This is a development milestone, not a hardened security boundary: window ids
may change between verification and the capture backend's internal binding.
Windows uses Windows Graphics Capture; macOS uses Quartz (see platform_support).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import os
import sys
import threading
import uuid

from .approval_manager import ApprovalManager, WindowApproval
from .platform_support import capture_supported, default_capture_factory


class CaptureDenied(RuntimeError):
    """Capture was not authorized or could not be verified."""


@dataclass(frozen=True)
class CaptureResult:
    image_path: Path
    hwnd: int
    pid: int
    captured_at: str


def capture_one_frame(manager: ApprovalManager, hwnd: int, output_dir: Path,
                      capture_factory=None) -> CaptureResult:
    """Capture one frame from a previously approved HWND, never a monitor.

    Output is written only after pre/post capture approval checks. An untrusted
    or changed window produces no committed screenshot. This cannot eliminate
    all TOCTOU races inside the capture library.
    """
    if capture_factory is None:
        supported, reason = capture_supported()
        if not supported:
            raise CaptureDenied(reason)
    if not manager.is_authorized(hwnd):
        raise CaptureDenied('Window is not currently approved or identity changed.')
    approval = next((a for a in manager.snapshot() if a.hwnd == hwnd), None)
    if approval is None:
        raise CaptureDenied('Approval disappeared.')
    if capture_factory is None:
        try:
            capture_factory = default_capture_factory()
        except (ImportError, RuntimeError) as exc:
            raise CaptureDenied(str(exc)) from exc

    # Import and instantiate only after approval. Explicit HWND, never monitor.
    try:
        capture = capture_factory(cursor_capture=False, monitor_index=None,
                                  window_name=None, window_hwnd=hwnd)
    except Exception as exc:
        raise CaptureDenied(f'Could not bind approved HWND: {exc}') from exc

    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    filename = f'window_{hwnd}_{stamp}_{uuid.uuid4().hex[:8]}.png'
    directory = Path(output_dir)
    temporary = directory / (filename + '.partial.png')
    destination = directory / filename
    state = {'saved': False, 'error': None, 'timestamp': None}
    done = threading.Event()

    @capture.event
    def on_frame_arrived(frame, control):
        try:
            if done.is_set():
                return
            if not manager.is_authorized(hwnd):
                raise CaptureDenied('Window identity changed before frame save.')
            directory.mkdir(parents=True, exist_ok=True)
            frame.save_as_image(str(temporary))
            if not manager.is_authorized(hwnd):
                raise CaptureDenied('Window identity changed after frame save.')
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise CaptureDenied('Capture library did not save a valid image file.')
            os.replace(temporary, destination)
            state['timestamp'] = datetime.now(timezone.utc).isoformat()
            state['saved'] = True
        except Exception as exc:
            state['error'] = exc
        finally:
            done.set()
            control.stop()

    @capture.event
    def on_closed():
        done.set()

    try:
        if not manager.is_authorized(hwnd):
            raise CaptureDenied('Window identity changed before starting capture.')
        capture.start()  # Returns once the first frame callback stops capture.
        if state['error']:
            raise CaptureDenied(str(state['error'])) from state['error']
        if not state['saved']:
            raise CaptureDenied('Capture ended without an image (closed/unsupported window).')
        if not manager.is_authorized(hwnd):
            raise CaptureDenied('Window identity changed after capture.')
        return CaptureResult(destination, approval.hwnd, approval.pid, state['timestamp'])
    except CaptureDenied:
        destination.unlink(missing_ok=True)
        raise
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise CaptureDenied(f'Window capture failed: {exc}') from exc
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    """Interactive development test: approval and capture share one process."""
    from .window_discovery import discover_windows, validate_approved_window
    from .process_identity import get_process_creation_time
    supported, reason = capture_supported()
    if not supported:
        print(reason)
        return 1
    manager = ApprovalManager(validate_approved_window, get_process_creation_time)
    windows = discover_windows()
    if not windows:
        print('No capturable windows were discovered.')
        return 1
    print('\nScreenSense — one-frame capture test (no continuous recording)')
    for index, window in enumerate(windows, 1):
        print(f"{index:2}. {window['title'][:85]} (PID {window['pid']})")
    try:
        choice = int(input('\nEnter the number of ONE window to approve and capture (0 cancels): '))
    except (ValueError, EOFError, KeyboardInterrupt):
        print('\nCancelled.'); return 1
    if choice == 0:
        print('Cancelled.'); return 0
    if not 1 <= choice <= len(windows):
        print('Invalid selection.'); return 1
    selected = windows[choice - 1]
    print(f"Selected: {selected['title']}")
    if input('Type APPROVE to authorize ONE screenshot: ').strip() != 'APPROVE':
        print('Not approved; no capture attempted.'); return 0
    if not manager.approve(selected):
        print('DENIED: target identity verification failed.'); return 1
    try:
        root = Path(__file__).resolve().parent.parent
        result = capture_one_frame(manager, selected['hwnd'], root / 'captures')
        print(f'SUCCESS: original screenshot saved at {result.image_path}')
        return 0
    except CaptureDenied as exc:
        print(f'CAPTURE DENIED/FAILED: {exc}')
        return 1
    finally:
        manager.revoke_all()


if __name__ == '__main__':
    raise SystemExit(main())
