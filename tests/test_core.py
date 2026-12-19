# -*- coding: utf-8 -*-
"""Core tests for inbox-tidy (pure standard library, no host needed)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import core  # noqa: E402


def write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return path


class CoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="inbox-tidy-test-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.src = self.tmp / "inbox"
        self.dst = self.tmp / "organized"
        self.src.mkdir()

    def plan(self, **kwargs):
        state = core.default_state()
        updated, plan = core.plan_files(
            state,
            source_dir=self.src,
            dest_dir=self.dst,
            **kwargs,
        )
        return updated, plan


class ClassifyTests(unittest.TestCase):
    def test_extension_mapping(self):
        cases = {
            "a.pdf": "documents",
            "a.DOCX": "documents",
            "a.png": "images",
            "a.JPG": "images",
            "a.xlsx": "spreadsheets",
            "a.csv": "spreadsheets",
            "a.pptx": "presentations",
            "a.zip": "archives",
            "a.7z": "archives",
            "a.exe": "installers",
            "a.msi": "installers",
            "a.mp3": "audio",
            "a.mp4": "video",
            "a.py": "code",
            "a.json": "code",
            "a.epub": "ebooks",
            "a.unknown": "others",
        }
        tmp = Path(tempfile.mkdtemp(prefix="inbox-tidy-cls-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        for name, expected in cases.items():
            path = write(tmp / name, b"data")
            self.assertEqual(core.classify_file(path), expected, name)

    def test_magic_sniff_when_extension_unknown(self):
        tmp = Path(tempfile.mkdtemp(prefix="inbox-tidy-magic-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        samples = {
            "doc.bin": (b"%PDF-1.7\n...", "documents"),
            "shot.bin": (b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "images"),
            "photo.bin": (b"\xff\xd8\xff\xe0" + b"\x00" * 8, "images"),
            "pic": (b"GIF89a" + b"\x00" * 8, "images"),
            "pack.bin": (b"PK\x03\x04" + b"\x00" * 8, "archives"),
            "song.bin": (b"ID3\x04" + b"\x00" * 8, "audio"),
        }
        for name, (data, expected) in samples.items():
            path = write(tmp / name, data)
            self.assertEqual(core.classify_file(path), expected, name)
        self.assertEqual(core.classify_file(write(tmp / "notes.xyz", b"hello")), "others")


class PlanTests(CoreTestCase):
    def test_plan_basic_classification_and_duplicate(self):
        write(self.src / "发票.pdf", b"%PDF-1.7 invoice")
        write(self.src / "截图.png", b"\x89PNG\r\n\x1a\n" + b"1" * 20)
        write(self.src / "预算.xlsx", b"PK\x03\x04" + b"2" * 10)
        write(self.src / "旧合同.pdf", b"%PDF-1.7 invoice")  # same bytes as 发票.pdf
        write(self.src / "mystery.bin", b"\x89PNG\r\n\x1a\n" + b"3" * 20)
        write(self.src / "notes.xyz", b"plain text")

        state, plan = self.plan()

        self.assertEqual(plan["plan_id"], "p-0001")
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(state["next_plan"], 2)
        summary = plan["summary"]
        self.assertEqual(summary["scanned"], 6)
        self.assertEqual(summary["move"], 5)
        self.assertEqual(summary["skip_duplicate"], 1)
        self.assertEqual(summary["ignored"], 0)

        by_name = {e["name"]: e for e in plan["entries"]}
        self.assertEqual(by_name["发票.pdf"]["action"], "move")
        self.assertEqual(by_name["发票.pdf"]["category"], "documents")
        self.assertEqual(Path(by_name["发票.pdf"]["dest"]), self.dst / "documents" / "发票.pdf")
        self.assertEqual(by_name["旧合同.pdf"]["action"], "skip_duplicate")
        self.assertEqual(by_name["旧合同.pdf"]["duplicate_of"], "发票.pdf")
        self.assertIsNone(by_name["旧合同.pdf"]["dest"])
        self.assertEqual(by_name["mystery.bin"]["category"], "images")
        self.assertEqual(by_name["notes.xyz"]["category"], "others")
        self.assertEqual(summary["by_category"], {
            "documents": 1,
            "images": 2,
            "spreadsheets": 1,
            "others": 1,
        })

        # plan must not touch the filesystem
        self.assertEqual(sorted(p.name for p in self.src.iterdir()), sorted([
            "发票.pdf", "截图.png", "预算.xlsx", "旧合同.pdf", "mystery.bin", "notes.xyz",
        ]))
        self.assertFalse(self.dst.exists())

    def test_plan_skips_hidden_temp_and_non_files(self):
        write(self.src / "report.docx", b"doc")
        write(self.src / ".DS_Store", b"x")
        write(self.src / ".hidden", b"x")
        write(self.src / "~$report.docx", b"x")
        write(self.src / "Thumbs.db", b"x")
        write(self.src / "desktop.ini", b"x")
        write(self.src / "download.tmp", b"x")
        write(self.src / "big.zip.part", b"x")
        write(self.src / "sub" / "inner.pdf", b"%PDF-1.7")

        state, plan = self.plan()

        names = [e["name"] for e in plan["entries"]]
        self.assertEqual(names, ["report.docx"])
        self.assertEqual(plan["summary"]["ignored"], 7)
        self.assertEqual(plan["summary"]["scanned"], 8)
        self.assertEqual(plan["summary"]["move"], 1)

    def test_plan_conflict_renaming_against_existing_and_in_plan(self):
        write(self.src / "合同.pdf", b"%PDF-1.7 new")
        write(self.dst / "documents" / "合同.pdf", b"%PDF-1.7 old")
        write(self.dst / "documents" / "合同 (2).pdf", b"%PDF-1.7 older")

        state, plan = self.plan()

        entry = next(e for e in plan["entries"] if e["name"] == "合同.pdf")
        self.assertEqual(Path(entry["dest"]).name, "合同 (3).pdf")
        self.assertEqual(plan["summary"]["conflicts_renamed"][0]["dest"], str(self.dst / "documents" / "合同 (3).pdf"))
        # existing files untouched
        self.assertEqual((self.dst / "documents" / "合同.pdf").read_bytes(), b"%PDF-1.7 old")

    def test_plan_month_layout_uses_mtime(self):
        for name, month in (("oct.pdf", 10), ("nov.pdf", 11), ("dec.txt", 12)):
            path = write(self.src / name, f"content-{name}".encode())
            stamp = datetime(2026, month, 15, 12, 0, 0).timestamp()
            os.utime(path, (stamp, stamp))
        # a second file in the same month to make sure both land in one month folder
        path = write(self.src / "oct-2.pdf", b"another october")
        stamp = datetime(2026, 10, 20, 12, 0, 0).timestamp()
        os.utime(path, (stamp, stamp))

        state, plan = self.plan(layout="month")

        dests = {e["name"]: Path(e["dest"]).relative_to(self.dst).as_posix() for e in plan["entries"]}
        self.assertEqual(dests["oct.pdf"], "documents/2026-10/oct.pdf")
        self.assertEqual(dests["oct-2.pdf"], "documents/2026-10/oct-2.pdf")
        self.assertEqual(dests["nov.pdf"], "documents/2026-11/nov.pdf")
        self.assertEqual(dests["dec.txt"], "documents/2026-12/dec.txt")

    def test_custom_rules_extend_and_override(self):
        write(self.src / "server.log", b"log")
        write(self.src / "design.psd", b"psd")
        write(self.src / "scan.abcd", b"abcd")

        state, plan = self.plan(rules={"Logs": [".log", "LOG"], "design": [".psd"], "documents": [".abcd"]})

        dests = {e["name"]: Path(e["dest"]).relative_to(self.dst).as_posix() for e in plan["entries"]}
        self.assertEqual(dests["server.log"], "logs/server.log")
        self.assertEqual(dests["design.psd"], "design/design.psd")
        self.assertEqual(dests["scan.abcd"], "documents/scan.abcd")
        self.assertEqual(plan["rules"], {"logs": [".log"], "design": [".psd"], "documents": [".abcd"]})

    def test_custom_rules_validation(self):
        with self.assertRaises(core.TidyError):
            self.plan(rules={"../evil": [".log"]})
        with self.assertRaises(core.TidyError):
            self.plan(rules={"logs": ["log"]})  # must start with a dot
        with self.assertRaises(core.TidyError):
            self.plan(rules={"logs": ".log"})  # must be a list
        with self.assertRaises(core.TidyError):
            self.plan(rules={"logs": [".."]})
        with self.assertRaises(core.TidyError):
            self.plan(rules={"logs": [".a/b"]})

    def test_invalid_layout(self):
        write(self.src / "a.pdf", b"x")
        with self.assertRaises(core.TidyError):
            self.plan(layout="year")

    def test_nested_and_equal_directories_rejected(self):
        write(self.src / "a.pdf", b"x")
        state = core.default_state()
        with self.assertRaises(core.TidyError):
            core.plan_files(state, source_dir=self.src, dest_dir=self.src / "sorted")
        with self.assertRaises(core.TidyError):
            core.plan_files(state, source_dir=self.src, dest_dir=self.src)
        with self.assertRaises(core.TidyError):
            core.plan_files(state, source_dir=self.src / "sub", dest_dir=self.src)

    def test_missing_or_empty_source_rejected(self):
        state = core.default_state()
        with self.assertRaises(core.TidyError):
            core.plan_files(state, source_dir=self.tmp / "missing", dest_dir=self.dst)
        write(self.src / ".hidden", b"x")
        with self.assertRaises(core.TidyError):
            core.plan_files(state, source_dir=self.src, dest_dir=self.dst)

    def test_duplicate_canonical_is_first_sorted(self):
        write(self.src / "b.txt", b"same")
        write(self.src / "a.txt", b"same")
        write(self.src / "c.txt", b"different")
        state, plan = self.plan()
        by_name = {e["name"]: e for e in plan["entries"]}
        self.assertEqual(by_name["a.txt"]["action"], "move")
        self.assertEqual(by_name["b.txt"]["action"], "skip_duplicate")
        self.assertEqual(by_name["b.txt"]["duplicate_of"], "a.txt")
        self.assertEqual(by_name["c.txt"]["action"], "move")

    def test_sha256_and_mtime_recorded(self):
        path = write(self.src / "a.pdf", b"%PDF-1.7 abc")
        state, plan = self.plan()
        entry = plan["entries"][0]
        self.assertEqual(entry["sha256"], core.sha256_file(path))
        self.assertEqual(entry["mtime_ns"], path.stat().st_mtime_ns)
        self.assertEqual(entry["size"], path.stat().st_size)


class ApplyUndoTests(CoreTestCase):
    def _populate(self):
        write(self.src / "发票.pdf", b"%PDF-1.7 invoice")
        write(self.src / "截图.png", b"\x89PNG\r\n\x1a\n" + b"1" * 20)
        write(self.src / "旧合同.pdf", b"%PDF-1.7 invoice")
        write(self.src / "未知.xyz", b"plain text")

    def test_apply_moves_files_and_is_idempotent(self):
        self._populate()
        state, plan = self.plan()
        state, outcome = core.apply_plan(state, plan["plan_id"])

        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["batch_id"], "b-0001")
        self.assertEqual(outcome["moved"], 3)
        self.assertEqual(outcome["skipped_duplicates"], 1)
        self.assertTrue((self.dst / "documents" / "发票.pdf").is_file())
        self.assertTrue((self.dst / "images" / "截图.png").is_file())
        self.assertTrue((self.dst / "others" / "未知.xyz").is_file())
        self.assertFalse((self.src / "发票.pdf").exists())
        self.assertTrue((self.src / "旧合同.pdf").exists())  # duplicate stays

        plan_after = next(p for p in state["plans"] if p["plan_id"] == plan["plan_id"])
        self.assertEqual(plan_after["status"], "applied")
        batch = state["batches"][-1]
        self.assertEqual(batch["status"], "applied")
        self.assertEqual(batch["plan_id"], plan["plan_id"])
        self.assertEqual(len(batch["done"]), 3)

        # second apply of the same plan does not move anything or add a batch
        state, outcome2 = core.apply_plan(state, plan["plan_id"])
        self.assertTrue(outcome2["ok"])
        self.assertTrue(outcome2["already_applied"])
        self.assertEqual(outcome2["batch_id"], "b-0001")
        self.assertEqual(len(state["batches"]), 1)

    def test_apply_rejects_stale_plan_modified_deleted_dest_conflict(self):
        self._populate()
        state, plan = self.plan()
        # modify one source after planning
        target = self.src / "发票.pdf"
        target.write_bytes(b"%PDF-1.7 CHANGED")
        with self.assertRaises(core.TidyError) as ctx:
            core.apply_plan(state, plan["plan_id"])
        self.assertIn("已过期", str(ctx.exception))
        self.assertTrue(target.exists())
        self.assertFalse((self.dst / "documents" / "发票.pdf").exists())
        self.assertEqual(state["batches"], [])
        self.assertEqual(next(p for p in state["plans"] if p["plan_id"] == plan["plan_id"])["status"], "planned")

        # deleted source
        state2, plan2 = self.plan()
        (self.src / "截图.png").unlink()
        with self.assertRaises(core.TidyError):
            core.apply_plan(state2, plan2["plan_id"])
        self.assertFalse(self.dst.exists())

        # dest conflict appeared after planning
        (self.src / "截图.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 20)
        state3, plan3 = self.plan()
        write(self.dst / "images" / "截图.png", b"other existing file")
        with self.assertRaises(core.TidyError) as ctx3:
            core.apply_plan(state3, plan3["plan_id"])
        self.assertIn("目标", str(ctx3.exception))
        self.assertEqual((self.dst / "images" / "截图.png").read_bytes(), b"other existing file")
        self.assertTrue((self.src / "截图.png").exists())

    def test_apply_unknown_plan(self):
        with self.assertRaises(core.TidyError):
            core.apply_plan(core.default_state(), "p-9999")

    def test_undo_restores_files_and_removes_created_dirs(self):
        self._populate()
        state, plan = self.plan()
        state, outcome = core.apply_plan(state, plan["plan_id"])
        self.assertTrue(self.dst.exists())

        state, undo = core.undo_batch(state)
        self.assertTrue(undo["ok"])
        self.assertEqual(undo["batch_id"], outcome["batch_id"])
        self.assertEqual(undo["restored"], 3)
        for name in ("发票.pdf", "截图.png", "旧合同.pdf", "未知.xyz"):
            self.assertTrue((self.src / name).is_file(), name)
        self.assertEqual((self.src / "发票.pdf").read_bytes(), b"%PDF-1.7 invoice")
        self.assertFalse(self.dst.exists())  # created dest dirs cleaned up
        batch = state["batches"][-1]
        self.assertEqual(batch["status"], "undone")
        self.assertEqual(next(p for p in state["plans"] if p["plan_id"] == plan["plan_id"])["status"], "undone")

        with self.assertRaises(core.TidyError):
            core.undo_batch(state)  # nothing left to undo
        with self.assertRaises(core.TidyError):
            core.apply_plan(state, plan["plan_id"])  # undone plan cannot be re-applied
        with self.assertRaises(core.TidyError):
            core.undo_batch(state, batch["batch_id"])  # already undone

    def test_undo_refuses_when_dest_modified_or_source_occupied(self):
        self._populate()
        state, plan = self.plan()
        state, outcome = core.apply_plan(state, plan["plan_id"])
        moved = self.dst / "documents" / "发票.pdf"
        moved.write_bytes(b"user edited it")

        with self.assertRaises(core.TidyError) as ctx:
            core.undo_batch(state, outcome["batch_id"])
        self.assertIn("修改", str(ctx.exception))
        self.assertTrue(moved.exists())
        self.assertFalse((self.src / "发票.pdf").exists())
        self.assertEqual(state["batches"][-1]["status"], "applied")

        # restore content and occupy the original path instead
        moved.write_bytes(b"%PDF-1.7 invoice")
        write(self.src / "发票.pdf", b"new file at old place")
        with self.assertRaises(core.TidyError) as ctx2:
            core.undo_batch(state, outcome["batch_id"])
        self.assertIn("原位置", str(ctx2.exception))
        self.assertEqual((self.dst / "images" / "截图.png").read_bytes(), b"\x89PNG\r\n\x1a\n" + b"1" * 20)

    def test_partial_failure_journal_and_undo(self):
        write(self.src / "a.pdf", b"%PDF-1.7 a")
        write(self.src / "b.png", b"\x89PNG\r\n\x1a\n" + b"b" * 10)
        write(self.src / "c.pdf", b"%PDF-1.7 c")
        state, plan = self.plan()
        # block the creation of dest/images by putting a file in its place
        self.dst.mkdir()
        write(self.dst / "images", b"blocker")

        with self.assertRaises(core.TidyError) as ctx:
            core.apply_plan(state, plan["plan_id"])
        self.assertIn("b-0001", str(ctx.exception))
        # a.pdf sorted first -> moved; then b.png failed -> c.pdf not attempted
        self.assertFalse((self.src / "a.pdf").exists())
        self.assertTrue((self.src / "b.png").exists())
        self.assertTrue((self.src / "c.pdf").exists())
        batch = state["batches"][-1]
        self.assertEqual(batch["status"], "partial")
        self.assertEqual([Path(m["source"]).name for m in batch["done"]], ["a.pdf"])

        # undo partial batch: only the moved file goes back; blocker file untouched
        state, undo = core.undo_batch(state)
        self.assertEqual(undo["restored"], 1)
        self.assertTrue((self.src / "a.pdf").is_file())
        self.assertEqual((self.dst / "images").read_bytes(), b"blocker")
        self.assertTrue((self.dst / "images").is_file())
        self.assertEqual(state["batches"][-1]["status"], "undone")

    def test_tampered_state_paths_rejected(self):
        self._populate()
        state, plan = self.plan()
        plan["entries"][0]["dest"] = str(self.tmp / "escape" / "x.pdf")
        with self.assertRaises(core.TidyError):
            core.apply_plan(state, plan["plan_id"])
        self.assertTrue((self.src / "发票.pdf").exists())

    def test_history_summary(self):
        self._populate()
        state, plan = self.plan()
        state, outcome = core.apply_plan(state, plan["plan_id"])
        history = core.list_history(state)
        self.assertEqual(len(history["plans"]), 1)
        self.assertEqual(history["plans"][0]["plan_id"], "p-0001")
        self.assertEqual(history["plans"][0]["status"], "applied")
        self.assertEqual(history["batches"][0]["batch_id"], "b-0001")
        self.assertEqual(history["batches"][0]["status"], "applied")
        self.assertEqual(history["batches"][0]["moved"], 3)

    def test_state_roundtrip_json_and_defaults(self):
        state = core.load_state(None)
        self.assertEqual(state["schema_version"], 1)
        self.assertEqual(state["plans"], [])
        raw = json.loads(json.dumps(state, ensure_ascii=False))
        self.assertEqual(core.load_state(raw), state)


if __name__ == "__main__":
    unittest.main(verbosity=2)
