
"""Import real ScreenSense recordings into SQLite."""

from src.database.memory_db import MemoryDatabase
from src.database.session_indexer import (
    index_all_sessions,
)


def main():
    with MemoryDatabase() as db:
        results, errors = index_all_sessions(
            db,
            "recordings",
        )

        print("\n=== INDEXED SESSIONS ===")

        for result in results:
            print(
                f"{result['session']} | "
                f"{result['application']} | "
                f"{result['frames']} frames"
            )

        print("\n=== DATABASE COUNTS ===")
        print(db.counts())

        print("\n=== RECENT FRAMES ===")

        for row in db.search_frames(limit=10):
            print(
                row["captured_at"],
                "|",
                row["display_name"],
                "|",
                row["session_key"],
                "| Frame",
                row["frame_number"],
                "| Keyframe:",
                bool(row["is_keyframe"]),
            )

        if errors:
            print("\n=== IMPORT ERRORS ===")

            for error in errors:
                print(
                    error["session"],
                    ":",
                    error["error"],
                )

        else:
            print("\nAll discovered sessions indexed.")


if __name__ == "__main__":
    main()
