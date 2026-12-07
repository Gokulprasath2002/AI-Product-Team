"""The Docker test sandbox. Skipped when Docker is not available (e.g. in CI)."""

import io
import tarfile

import pytest

import sandbox

pytestmark = pytest.mark.docker


def tar_of(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_passing_tests_pass():
    test = "from src.m import f\n\ndef test_f():\n    assert f() == 2\n"
    ok, out = sandbox.run_tests(tar_of({"src/m.py": "def f():\n    return 2\n", "tests/test_m.py": test}))
    assert ok, out


def test_failing_tests_fail():
    ok, _ = sandbox.run_tests(tar_of({"tests/test_x.py": "def test_x():\n    assert False\n"}))
    assert not ok


def test_no_network_inside():
    code = ("import socket\n\ndef test_net():\n    try:\n        socket.create_connection(('1.1.1.1', 53), timeout=2)\n"
            "    except OSError:\n        return\n    raise AssertionError('network reachable')\n")
    ok, out = sandbox.run_tests(tar_of({"tests/test_net.py": code}))
    assert ok, out


def test_no_tests_is_a_failure():
    ok, out = sandbox.run_tests(tar_of({"src/a.py": "x = 1\n"}))
    assert not ok and "no tests" in out
