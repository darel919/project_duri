import hashlib
import sys
import tempfile
import unittest
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))
sys.path.insert(0, str(DATA_DIR.parent))

from site_baseline import compare_hashes, pinned_sha256, sha256


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class SiteBaselinePinTest(unittest.TestCase):
    def test_crlf_text_pins_match_lf_digests(self):
        content_lf = b'{"a":1}\n{"b":2}\n'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for suffix in (".geojson", ".json"):
                name = f"input{suffix}"
                (root / name).write_bytes(content_lf.replace(b"\n", b"\r\n"))
                report = compare_hashes(root, {name: digest(content_lf)})
                self.assertTrue(report[name]["matches"], name)
                self.assertEqual(report[name]["sha256"], digest(content_lf), name)

    def test_changed_text_pin_still_fails(self):
        content_lf = b'{"a":1}\n{"b":2}\n'
        changed_crlf = b'{"a":9}\r\n{"b":2}\r\n'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for suffix in (".geojson", ".json"):
                name = f"input{suffix}"
                (root / name).write_bytes(changed_crlf)
                report = compare_hashes(root, {name: digest(content_lf)})
                self.assertFalse(report[name]["matches"], name)

    def test_binary_pins_are_exact(self):
        content_crlf = b"\x00a\r\nb\xff"
        content_lf = content_crlf.replace(b"\r\n", b"\n")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for suffix in (".glb", ".wasm"):
                name = f"asset{suffix}"
                (root / name).write_bytes(content_crlf)
                self.assertTrue(compare_hashes(root, {name: digest(content_crlf)})[name]["matches"], name)
                self.assertFalse(compare_hashes(root, {name: digest(content_lf)})[name]["matches"], name)
                (root / name).write_bytes(content_lf)
                self.assertFalse(compare_hashes(root, {name: digest(content_crlf)})[name]["matches"], name)

    def test_raw_sha256_is_unchanged(self):
        content_lf = b'{"a":1}\n'
        content_crlf = content_lf.replace(b"\n", b"\r\n")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.geojson"
            path.write_bytes(content_crlf)
            self.assertEqual(sha256(path), digest(content_crlf))
            self.assertEqual(pinned_sha256(path), digest(content_lf))

    def test_missing_pinned_file_does_not_match(self):
        with tempfile.TemporaryDirectory() as directory:
            report = compare_hashes(Path(directory), {"missing.geojson": "0" * 64})
            self.assertIsNone(report["missing.geojson"]["sha256"])
            self.assertFalse(report["missing.geojson"]["matches"])


if __name__ == "__main__":
    unittest.main()
