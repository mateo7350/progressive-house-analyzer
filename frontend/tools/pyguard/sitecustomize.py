"""Loaded (via PYTHONPATH) by every Python process an `npm test` run starts: refuses to write, rename or delete anything
under the protected roots (PHA_PROTECTED_ROOTS). The Node side is tools/guard-real-data.cjs."""
import json
import os
import sys

_ROOTS = tuple(os.path.normcase(os.path.abspath(r)) + os.sep for r in json.loads(os.environ.get("PHA_PROTECTED_ROOTS", "[]")))
# audit event -> which arguments are paths that get changed
_PATHS = {"os.remove": (0,), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,), "os.rename": (0, 1),
          "shutil.copyfile": (1,), "shutil.rmtree": (0,), "sqlite3.connect": (0,)}


def _hook(event, args):
    if event == "open":
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        if not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND):
            return
        targets = (args[0],)
    elif event in _PATHS:
        targets = tuple(args[i] for i in _PATHS[event])
    else:
        return
    for target in targets:
        if isinstance(target, (str, bytes, os.PathLike)):
            full = os.path.normcase(os.path.abspath(os.fsdecode(target))) + os.sep
            if full.startswith(_ROOTS):
                raise PermissionError(f"guard-real-data: a test tried to change {os.fsdecode(target)} ({event})")


if _ROOTS:
    sys.addaudithook(_hook)
