"""Run pytest with a clean environment and Python-level network egress blocked.

Derived from the EXI-002 offline guard. Usage (from product/backend):

    .venv\\Scripts\\python.exe -I -B tools\\offline_pytest.py [pytest args]

Only the loopback socketpair that asyncio uses internally is allowed. Every DNS lookup, connect,
bind or send attempt raises PermissionError and is counted, so a test that reaches the network fails.
The external PostgreSQL variables are removed, so the shared fixture uses temporary SQLite files.
"""
import collections
import os
import pathlib
import socket
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
KEEP = {"SYSTEMROOT", "WINDIR", "PATH", "COMSPEC", "TMP", "TEMP", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"}
keep = {k: v for k, v in os.environ.items() if k.upper() in KEEP}
os.environ.clear()
os.environ.update(keep)
profile = tempfile.mkdtemp(prefix="exilens-qa-")
os.environ.update({k: profile for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")})
os.environ.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHON_DOTENV_DISABLED="1",
                  DATABASE_URL="sqlite:///:memory:")
blocked = collections.Counter()
# Windows has no native socketpair; asyncio's loopback pair is built in Python. The helper is named
# _fallback_socketpair on 3.12+ and socketpair on 3.11.
PAIR = getattr(socket, "_fallback_socketpair", socket.socketpair)
PAIR_CODE = getattr(PAIR, "__code__", None)


def guard(event, args):
    if (event in {"socket.bind", "socket.connect"} and args[1][0] in {"::1", "127.0.0.1"}
            and sys._getframe(1).f_code is PAIR_CODE):
        return
    if event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto",
                 "socket.sendmsg", "socket.connect", "socket.bind"}:
        blocked[event] += 1
        raise PermissionError("offline test guard: " + event)


sys.addaudithook(guard)
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import pytest  # noqa: E402

print(sys.version, "pytest", pytest.__version__, flush=True)
rc = pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp", str(pathlib.Path(profile) / "tests"), *sys.argv[1:]])
print("Blocked socket operations:", dict(blocked), flush=True)
sys.exit(rc)
