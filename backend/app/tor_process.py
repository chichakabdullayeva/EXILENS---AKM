"""Start a local Tor client inside the worker container when reviewed onion pages are switched on.

No third service is needed: the worker starts `tor` as a child process that listens only on 127.0.0.1 (the SOCKS port
is never published). Nothing starts unless DARKWEB_ENABLED and DARKWEB_TOR_ENABLED are on and TOR_SOCKS_HOST is the
loopback address; with another host (for example a separate `tor` container in docker-compose) that proxy is used.
"""
import logging
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

from app import darkweb

log = logging.getLogger("exilens.tor")
LOCAL = ("127.0.0.1", "localhost")


def listening(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def start_if_enabled(*, which=shutil.which, popen=subprocess.Popen, probe=listening):
    """Start Tor when needed; returns the process, or None when it is off, external, missing or already running."""
    if not darkweb.tor_enabled():
        return None
    host, port = darkweb.socks_proxy()
    if host not in LOCAL:
        return None
    if probe("127.0.0.1", port):
        return None
    binary = which("tor")
    if not binary:
        log.warning("DARKWEB_TOR_ENABLED is on but the tor program is not installed; onion pages cannot be read.")
        return None
    data = Path(tempfile.gettempdir()) / "exilens-tor"
    data.mkdir(mode=0o700, exist_ok=True)
    command = [binary, "--SocksPort", f"127.0.0.1:{port}", "--ClientOnly", "1", "--DataDirectory", str(data),
               "--AvoidDiskWrites", "1", "--Log", "warn stdout"]
    log.info("Starting Tor (SOCKS on 127.0.0.1:%s)", port)
    return popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
