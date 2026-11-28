
"""Thread-safe, fail-closed window approval policy.

Approval checks are not atomic with Windows capture.
"""

from dataclasses import dataclass
from threading import RLock
from typing import Callable


@dataclass(frozen=True)
class WindowApproval:
    hwnd: int
    pid: int
    title: str
    creation_time: int


class ApprovalManager:
    def __init__(
        self,
        validate: Callable[[dict], bool],
        process_creation_time: Callable[[int], int | None],
    ):
        self._validate = validate
        self._process_creation_time = process_creation_time
        self._approvals: dict[int, WindowApproval] = {}
        self._lock = RLock()

    def snapshot(self) -> list[WindowApproval]:
        with self._lock:
            return list(self._approvals.values())

    def count(self) -> int:
        with self._lock:
            return len(self._approvals)

    def approve(self, discovered: dict) -> bool:
        """Approve a user-selected, verifiable window."""
        with self._lock:
            try:
                hwnd = discovered["hwnd"]
                pid = discovered["pid"]
                title = discovered["title"]

                if (
                    type(hwnd) is not int
                    or hwnd <= 0
                    or type(pid) is not int
                    or pid <= 0
                ):
                    return False

                if (
                    not isinstance(title, str)
                    or not title.strip()
                ):
                    return False

                created = self._process_creation_time(pid)

                if type(created) is not int or created <= 0:
                    return False

                approval = WindowApproval(
                    hwnd, pid, title, created
                )

                if not self._validate(vars(approval)):
                    return False

            except (
                KeyError,
                TypeError,
                ValueError,
                OSError,
            ):
                return False

            self._approvals[hwnd] = approval
            return True

    def revoke(self, hwnd: int) -> bool:
        with self._lock:
            return self._approvals.pop(hwnd, None) is not None

    def revoke_all(self) -> int:
        with self._lock:
            count = len(self._approvals)
            self._approvals.clear()
            return count

    def revalidate(self) -> list[WindowApproval]:
        with self._lock:
            revoked = []

            for approval in list(self._approvals.values()):
                if not self._is_valid(approval):
                    self._approvals.pop(approval.hwnd, None)
                    revoked.append(approval)

            return revoked

    def _is_valid(self, approval: WindowApproval) -> bool:
        try:
            return bool(self._validate(vars(approval)))
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
        ):
            return False

    def is_authorized(self, hwnd: int) -> bool:
        """Check authorization at this instant."""
        with self._lock:
            approval = self._approvals.get(hwnd)

            if approval is None:
                return False

            if not self._is_valid(approval):
                self._approvals.pop(hwnd, None)
                return False

            return True
