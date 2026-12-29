import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("prepare_lpk", Path(__file__).with_name("prepare-lpk.py"))
prepare_lpk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_lpk)


class PackageBoundaryTest(unittest.TestCase):
    profile = {"exports": [], "contentFiles": ["bin/ediary-server", "start.sh"], "binary": "bin/ediary-server"}
    def package(self, root, extra=None, link=False, bundle=None):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as content:
            files = {"bin/ediary-server": b"\x7fELF\x02\x01" + b"\0" * 12 + b"\x3e\x00", "start.sh": b"#!/bin/sh\nexec /lzcapp/pkg/content/bin/ediary-server\n"}
            files.update(bundle or {})
            if extra:
                files[extra] = b"private data"
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.mode = 0o755
                info.size = len(data)
                if link and name == "start.sh":
                    info.type = tarfile.SYMTYPE
                    info.linkname = "/etc/passwd"
                    info.size = 0
                content.addfile(info, io.BytesIO(data))
        path = Path(root) / "app.lpk"
        with tarfile.open(path, mode="w") as package:
            for name in {"package.yml", "manifest.yml", "icon.png", "content.tar"}:
                data = stream.getvalue() if name == "content.tar" else b"metadata"
                info = tarfile.TarInfo(name)
                info.size = len(data)
                package.addfile(info, io.BytesIO(data))
        return path

    def test_runtime_only_package(self):
        with tempfile.TemporaryDirectory() as root:
            prepare_lpk.verify_contents(self.package(root), self.profile, "0.16.9")

    def test_versioned_tool_and_licenses(self):
        cli = b"\x7fELF\x02\x01" + b"\0" * 12 + b"\x3e\x00payload"
        profile = {**self.profile, "bundledTools": {"ming-cli": {
            "since": "0.16.10", "sha256": hashlib.sha256(cli).hexdigest(),
            "licenses": ["licenses/ming-cli/NOTICE.txt"],
        }}}
        bundle = {"ming-cli": cli, "licenses/ming-cli/NOTICE.txt": b"notice"}
        with tempfile.TemporaryDirectory() as root:
            prepare_lpk.verify_contents(self.package(root), profile, "0.16.9")
            prepare_lpk.verify_contents(self.package(root, bundle=bundle), profile, "0.16.10")
            for version, files in [("0.16.9", bundle), ("0.16.10", {}),
                                   ("0.16.10", {"ming-cli": cli}),
                                   ("0.16.11", {**bundle, "ming-cli": cli + b"changed"}),
                                   ("0.17.0", {**bundle, "licenses/ming-cli/unlisted": b"extra"})]:
                with self.subTest(version=version, files=files), self.assertRaises(ValueError):
                    prepare_lpk.verify_contents(self.package(root, bundle=files), profile, version)

    def test_source_built_recognizer_and_licenses(self):
        cli = b"\x7fELF\x02\x01" + b"\0" * 12 + b"\x3e\x00payload"
        profile = {**self.profile, "builtTools": {"neko-tinyasr": {
            "since": "0.16.11", "licenses": ["licenses/tinyasr-GPL-3.0.txt"],
        }}}
        bundle = {"neko-tinyasr": cli, "licenses/tinyasr-GPL-3.0.txt": b"license"}
        with tempfile.TemporaryDirectory() as root:
            prepare_lpk.verify_contents(self.package(root), profile, "0.16.10")
            prepare_lpk.verify_contents(self.package(root, bundle=bundle), profile, "0.16.11")
            for version, files in [("0.16.10", bundle), ("0.16.11", {}),
                                   ("0.16.11", {"neko-tinyasr": cli}),
                                   ("0.16.11", {**bundle, "neko-tinyasr": b"script"}),
                                   ("0.16.11", {**bundle, "zh.tzf": b"weights"})]:
                with self.subTest(version=version, files=files), self.assertRaises(ValueError):
                    prepare_lpk.verify_contents(self.package(root, bundle=files), profile, version)

    def test_rejects_source_git_and_secret_files(self):
        for extra in ["main.go", ".git/config", ".env", "build.sh", "README.md", "../outside"]:
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as root:
                with self.assertRaises(ValueError):
                    prepare_lpk.verify_contents(self.package(root, extra), self.profile, "0.16.9")

    def test_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                prepare_lpk.verify_contents(self.package(root, link=True), self.profile, "0.16.9")


if __name__ == "__main__":
    unittest.main()
