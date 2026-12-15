# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Refuse every network connection from a training job started by scripts/colab_train_all.py.

The runner puts this directory first on PYTHONPATH, so Python imports this file at
start-up in every job it launches. Loopback and Unix sockets still work (joblib and
multiprocessing use them); any other address raises ``ConnectionRefusedError`` before
a packet is sent, and name lookups of non-local hosts fail. A job therefore cannot
download data, reach a broker or place an order, whatever library it uses.

It does nothing unless ``HOPEFX_NO_NETWORK=1`` is set, so importing it by accident
elsewhere changes nothing.
"""

from __future__ import annotations

import ipaddress
import os
import socket

_MESSAGE = "network is disabled for HOPEFX notebook training jobs (scripts/colab_train_all.py)"
_LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", ""}


def _is_local_host(host: object) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    name = host.strip().lower().rstrip(".")
    if name in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(name.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _is_local_address(family: int, address: object) -> bool:
    if family == getattr(socket, "AF_UNIX", object()):
        return True
    if isinstance(address, tuple) and address:
        return _is_local_host(address[0])
    return False


def install() -> None:
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address):  # type: ignore[no-untyped-def]
        if not _is_local_address(self.family, address):
            raise ConnectionRefusedError(_MESSAGE)
        return real_connect(self, address)

    def connect_ex(self, address):  # type: ignore[no-untyped-def]
        if not _is_local_address(self.family, address):
            raise ConnectionRefusedError(_MESSAGE)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):  # type: ignore[no-untyped-def]
        if host is not None and not _is_local_host(host):
            raise socket.gaierror(socket.EAI_NONAME, _MESSAGE)
        return real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]


if os.environ.get("HOPEFX_NO_NETWORK") == "1":
    install()
