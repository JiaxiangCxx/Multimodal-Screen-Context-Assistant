"""Process identity (creation time) for the current platform.

Windows returns a FILETIME, macOS microseconds since the epoch. Values are only
ever compared with an earlier value from the same machine.
"""

try:
    from .platform_support import get_process_creation_time, get_process_executable
except ImportError:  # executed as a plain script from inside src/
    from platform_support import get_process_creation_time, get_process_executable

__all__ = ["get_process_creation_time", "get_process_executable"]
