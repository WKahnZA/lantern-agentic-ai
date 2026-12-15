# Network guard for offline test runs: every outbound attempt is refused and counted in $NETGUARD_LOG.
import os, socket
_LOG = os.environ.get("NETGUARD_LOG", "/tmp/harness/netguard-attempts.log")
def _note(kind, target):
    try:
        with open(_LOG, "a") as f: f.write(f"{os.getpid()}\t{kind}\t{target}\t{os.environ.get('NETGUARD_SUITE','?')}\n")
    except Exception: pass
_orig_connect = socket.socket.connect
def _connect(self, addr):
    fam = getattr(self, "family", None)
    if fam == getattr(socket, "AF_UNIX", object()):
        return _orig_connect(self, addr)
    if isinstance(addr, tuple) and addr and str(addr[0]) in ("127.0.0.1", "::1", "localhost"):
        return _orig_connect(self, addr)   # loopback (a test's own local server) is not the network
    _note("connect", addr); raise OSError("netguard: network blocked")
socket.socket.connect = _connect
_orig_gai = socket.getaddrinfo
def _gai(host, *a, **k):
    if host in (None, "127.0.0.1", "::1", "localhost"): return _orig_gai(host, *a, **k)
    _note("getaddrinfo", host); raise socket.gaierror("netguard: network blocked")
socket.getaddrinfo = _gai
