#!/usr/bin/env python3
"""
Purges desktop.ini files and strips directory ReadOnly attributes left by cloud sync engines.
"""
import os
import stat
import sys
import ctypes

FILE_ATTRIBUTE_READONLY = 0x01
FILE_ATTRIBUTE_NORMAL = 0x80

def purge(target_dir):
    deleted_count = 0
    cleared_dir_count = 0

    for root, dirs, files in os.walk(target_dir):
        # Check and clear directory ReadOnly attribute
        try:
            attrs = ctypes.windll.kernel32.GetFileAttributesW(root)
            if attrs != -1 and (attrs & FILE_ATTRIBUTE_READONLY):
                ctypes.windll.kernel32.SetFileAttributesW(root, attrs & ~FILE_ATTRIBUTE_READONLY)
                cleared_dir_count += 1
        except Exception:
            pass

        for name in files:
            if name.lower() == "desktop.ini":
                file_path = os.path.join(root, name)
                try:
                    # Remove hidden/system/readonly attributes on file
                    ctypes.windll.kernel32.SetFileAttributesW(file_path, FILE_ATTRIBUTE_NORMAL)
                    os.chmod(file_path, stat.S_IWRITE)
                    os.remove(file_path)
                    deleted_count += 1
                except Exception as e:
                    print(f"Failed to remove {file_path}: {e}")

    return deleted_count, cleared_dir_count

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    print(f"Purging desktop.ini in: {target}")
    deleted, dirs_cleared = purge(target)
    print(f"Done. Deleted {deleted} desktop.ini files. Cleared ReadOnly flag on {dirs_cleared} directories.")
