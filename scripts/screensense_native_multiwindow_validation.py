"""Manual, consent-gated native two-window ScreenSense validation.

Run from project root: python -m scripts.screensense_native_multiwindow_validation
Never imported by automated test discovery. No desktop/monitor fallback.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from src.approval_manager import ApprovalManager
from src.platform_support import PLATFORM_NAME, capture_supported
from src.process_identity import get_process_creation_time
from src.window_discovery import discover_windows, validate_approved_window
from src.workflow.multi_window_coordinator import MultiWindowCoordinator


def choose_two(windows):
    print("\nVisible windows (only explicitly selected windows can be approved):")
    for index, window in enumerate(windows):
        print(f"  {index:>2}: {window['title']} (PID={window['pid']}, HWND={window['hwnd']})")
    raw = input("\nEnter exactly TWO distinct window numbers, separated by a comma (or q): ").strip()
    if raw.lower() == 'q':
        return None
    parts = [p.strip() for p in raw.split(',')]
    if len(parts) != 2 or not all(p.isdecimal() for p in parts):
        raise ValueError('Enter two nonnegative integer indices, such as 0,2')
    indices = [int(p) for p in parts]
    if len(set(indices)) != 2 or any(i >= len(windows) for i in indices):
        raise ValueError('Choose two different valid indices')
    chosen = [windows[i] for i in indices]
    if chosen[0]['hwnd'] == chosen[1]['hwnd']:
        raise ValueError('Both selections refer to the same HWND')
    print('\nSelected applications:')
    for window in chosen:
        print(f"  {window['title']} | PID={window['pid']} | HWND={window['hwnd']}")
    consent = input("Type APPROVE TWO WINDOWS to approve these exact windows and record them: ").strip()
    if consent != 'APPROVE TWO WINDOWS':
        print('Consent not given; nothing was recorded.')
        return None
    return chosen


def inspect_results(coordinator, selected):
    manifest_path = coordinator.workflow_dir / 'workflow.json'
    print(f'\nWorkflow manifest: {manifest_path}')
    if not manifest_path.is_file():
        print('ERROR: workflow manifest missing')
        return False
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    print('Workflow state:', manifest.get('state'))
    success = manifest.get('state') == 'completed'
    rows = {item['hwnd']: item for item in manifest.get('windows', [])}
    for window in selected:
        hwnd = window['hwnd']
        row = rows.get(hwnd)
        if row is None:
            print(f'FAIL: no manifest entry for HWND={hwnd}')
            success = False
            continue
        session = row.get('session_dir')
        print(f"\n{window['title']} (HWND={hwnd}): outcome={row.get('outcome')}; session={session}")
        if row.get('outcome') != 'completed' or not session:
            print('FAIL: recording did not complete:', row.get('error'))
            success = False
            continue
        metadata_file = Path(session) / 'metadata.json'
        if not metadata_file.is_file():
            print('FAIL: metadata.json missing')
            success = False
            continue
        metadata = json.loads(metadata_file.read_text(encoding='utf-8'))
        frames = metadata.get('frames', [])
        valid = (metadata.get('hwnd') == hwnd and
                 metadata.get('pid') == window['pid'] and
                 bool(metadata.get('ended_at')) and
                 len(frames) > 0 and
                 all((Path(session) / item['file']).is_file() and
                     (Path(session) / item['file']).stat().st_size > 0
                     for item in frames))
        print(f"Metadata status={metadata.get('status')}; frames={len(frames)}; valid={valid}")
        if not valid:
            success = False
    return success


def main():
    supported, reason = capture_supported()
    if not supported:
        print(f'Native window capture is unavailable on {PLATFORM_NAME}: {reason}')
        return 2
    print('ScreenSense manual native two-window validation')
    print('WARNING: Captured window contents are stored as original PNG files.')
    print('Use only non-sensitive test windows (e.g., blank Notepad/Paint or TextEdit/Preview).')
    print('Do not select windows containing passwords, messages, or personal information.')
    windows = discover_windows()
    if len(windows) < 2:
        print('Open two test applications and try again.')
        return 2
    try:
        selected = choose_two(windows)
    except ValueError as exc:
        print('Invalid selection:', exc)
        return 2
    if selected is None:
        return 0

    manager = ApprovalManager(
        validate=validate_approved_window,
        process_creation_time=get_process_creation_time,
    )
    for window in selected:
        if not manager.approve(window):
            manager.revoke_all()
            print('Approval validation failed for:', window['title'])
            return 2

    coordinator = MultiWindowCoordinator(manager=manager, root=Path('recordings'),
                                         interval_seconds=1.0, max_frames=120)
    started = False
    try:
        coordinator.start([window['hwnd'] for window in selected])
        started = True
        print('\nRecording both approved windows for 20 seconds.')
        print('Make visible changes in both windows. Ctrl+C requests shutdown.')
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if coordinator.status()['state'] in ('completed', 'completed_with_errors'):
                break
            time.sleep(0.2)
    except KeyboardInterrupt:
        print('\nInterrupted; requesting safe shutdown.')
    except Exception as exc:
        print('Capture workflow error:', exc)
        return 2
    finally:
        if started:
            stopped = coordinator.stop(timeout=10.0)
            if not stopped:
                print('WARNING: Shutdown incomplete. Native capture may still be active.')
        manager.revoke_all()

    if not started:
        return 2
    if not stopped:
        print('Do not delete active session files until capture fully terminates.')
        return 2
    passed = inspect_results(coordinator, selected)
    print('\nVALIDATION RESULT:', 'PASS' if passed else 'FAIL — inspect messages above')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
