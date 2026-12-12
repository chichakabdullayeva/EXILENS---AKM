import argparse
import collections
import os
from pathlib import Path
import socket
import sys
import tempfile


def main() -> int:
    parser = argparse.ArgumentParser(description="Run pytest against the authorized loopback PostgreSQL 17 cluster.")
    parser.add_argument("port", type=int)
    args, selectors = parser.parse_known_args()
    keep = {"SYSTEMROOT", "WINDIR", "PATH", "COMSPEC", "TMP", "TEMP", "TMPDIR", "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE", "LD_LIBRARY_PATH", "EXILENS_TEST_DATABASE_URL", "EXILENS_TEST_RUNNER_PASSWORD"}
    inherited = {k: v for k, v in os.environ.items() if k.upper() in keep or k.upper().startswith("PG")}
    os.environ.clear()
    os.environ.update(inherited)
    profile = tempfile.mkdtemp(prefix="exi003-pg-qa-")
    os.environ.update({k: profile for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")})
    os.environ.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHON_DOTENV_DISABLED="1",
                      DATABASE_URL="database-fixture-required")

    blocked = collections.Counter()
    # The Python-level socketpair is _fallback_socketpair on 3.12+ and socketpair on Windows 3.11.
    fallback = getattr(getattr(socket, "_fallback_socketpair", socket.socketpair), "__code__", None)
    def guard(event, arguments):
        if event in {"socket.bind", "socket.connect"}:
            address = arguments[1]
            if event == "socket.connect" and address == ("127.0.0.1", args.port):
                return
            if (isinstance(address, tuple) and address[0] in {"::1", "127.0.0.1"}
                    and sys._getframe(1).f_code is fallback):
                return
        if event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto",
                     "socket.sendmsg", "socket.connect", "socket.bind"}:
            blocked[event] += 1
            raise PermissionError("PostgreSQL QA socket guard: " + event)

    sys.addaudithook(guard)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import pytest

    print(sys.version, pytest.__version__, flush=True)
    rc = pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp", str(Path(profile) / "tests"),
                      *selectors, "--exilens-postgres-port", str(args.port)])
    print("Blocked socket operations:", dict(blocked))
    return int(rc) or int(any(event != "socket.bind" for event in blocked))


if __name__ == "__main__":
    sys.exit(main())
