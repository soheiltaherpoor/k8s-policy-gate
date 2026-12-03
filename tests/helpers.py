import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import gate  # noqa: E402


def make_fakes(directory):
    """Executable wrappers named like the real tools, all running fake_tool.py."""
    for tool in ("conftest", "kubeconform", "kube-linter"):
        path = os.path.join(directory, tool)
        with open(path, "w") as fh:
            fh.write('#!/bin/sh\nexec "%s" "%s" %s "$@"\n' % (sys.executable, os.path.join(HERE, "fakes", "fake_tool.py"), tool))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


class WithFakes(unittest.TestCase):
    mode = ""
    use_fakes = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        if self.use_fakes:
            make_fakes(self.tmp.name)
        self.saved = dict(os.environ)
        if self.use_fakes:
            os.environ["PATH"] = self.tmp.name + os.pathsep + os.environ["PATH"]
        else:
            os.environ["PATH"] = self.tmp.name  # an empty directory: no tools at all
        if self.mode:
            os.environ["FAKE_MODE"] = self.mode
        else:
            os.environ.pop("FAKE_MODE", None)
        self.addCleanup(self.restore_env)
        self.cwd = os.getcwd()
        os.chdir(ROOT)
        self.addCleanup(os.chdir, self.cwd)

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def gate(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main(list(argv))
        return code, out.getvalue()
