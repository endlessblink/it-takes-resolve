"""Runs the watcher against a stand-in Resolve, with real ffmpeg conversions of tiny clips.
python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import resolve_watch_daemon as wd  # noqa: E402

FFMPEG = shutil.which("ffmpeg-safe") or "ffmpeg"


def make_clip(path, seconds=1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([FFMPEG, "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=64x48:rate=10:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=duration={seconds}", "-shortest", path], check=True, capture_output=True)


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.dir = os.path.join(self.tmp, "intake")
        os.mkdir(self.dir)
        self.state = os.path.join(self.tmp, "state", "state.json")
        self.conf = os.path.join(self.tmp, "resolve.json")
        env = mock.patch.dict(os.environ, {"FAKE_RESOLVE": self.conf,
                                           "PYTHONPATH": os.path.join(HERE, "fake_resolve")})
        env.start()
        self.addCleanup(env.stop)
        self.resolve()
        self.out = io.StringIO()
        self.now = 1000.0
        self.w = self.watcher()

    def watcher(self, **kw):
        return wd.Watcher(self.dir, self.state, "Video intake", min_free_gb=kw.pop("min_free_gb", 0), **kw)

    def resolve(self, open=True, project=True, accept=True):
        with open_(self.conf, "w") as f:
            json.dump({"open": open, "project": project, "accept": accept}, f)

    def ticks(self, *steps):
        with contextlib.redirect_stdout(self.out):
            for step in steps:
                self.now += step
                self.w.tick(self.now)

    def imports(self):
        try:
            with open_(self.conf + ".imports") as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def test_new_file_is_converted_and_imported_once(self):
        self.ticks(0)
        make_clip(self.path("client", "shot.mp4"))
        self.ticks(15, 30, 15, 60, 5000)
        self.assertEqual(self.imports(), [{"paths": [self.path(".resolve", "client", "mp4", "shot.mov")],
                                           "bin": "Video intake/client", "folder_after": "user folder"}])
        codecs = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                 self.imports()[0]["paths"][0]], capture_output=True, text=True).stdout.split()
        self.assertEqual(codecs, ["prores", "pcm_s16le"])

    def test_mov_is_imported_and_same_names_do_not_collide(self):
        self.ticks(0)
        make_clip(self.path("a.mov"))
        make_clip(self.path("a.mkv"))
        self.ticks(15, 30, 60)
        self.assertEqual(sorted(i["paths"][0] for i in self.imports()),
                         [self.path(".resolve", "mkv", "a.mov"), self.path(".resolve", "mov", "a.mov")])

    def test_files_already_there_on_first_run_are_left_alone(self):
        make_clip(self.path("old.mp4"))
        self.ticks(0, 30, 30)
        self.w = self.watcher()
        self.ticks(30, 30)
        self.assertEqual(self.imports(), [])

    def test_growing_recording_waits_until_it_stops(self):
        self.ticks(0)
        make_clip(self.path("rec.mkv"))
        for _ in range(5):
            self.ticks(15)
            with open_(self.path("rec.mkv"), "ab") as f:
                f.write(b"\0" * 100)
        self.assertEqual(self.imports(), [])
        self.ticks(15, 10)
        self.assertEqual(self.imports(), [])
        self.ticks(15)
        self.assertEqual(len(self.imports()), 1)

    def test_resolve_closed_waits_without_converting_again(self):
        self.resolve(open=False)
        self.ticks(0)
        make_clip(self.path("a.mp4"))
        self.ticks(15, 30)
        made = os.stat(self.path(".resolve", "mp4", "a.mov")).st_mtime_ns
        self.ticks(*[60] * 20)
        self.resolve(project=False)
        self.ticks(60)
        self.assertEqual(self.imports(), [])
        self.w = self.watcher()   # also across a restart
        self.resolve()
        self.ticks(60)
        self.assertEqual(len(self.imports()), 1)
        self.assertEqual(os.stat(self.path(".resolve", "mp4", "a.mov")).st_mtime_ns, made)
        self.assertEqual(self.out.getvalue().count("is not open"), 1)

    def test_broken_file_backs_off_then_gives_up_until_it_changes(self):
        self.ticks(0)
        with open_(self.path("bad.mp4"), "wb") as f:
            f.write(b"not a video")
        with mock.patch.object(self.w, "run", wraps=self.w.run) as run:
            self.ticks(15, 30, 15, 15)
            self.assertEqual(run.call_count, 1)
            self.ticks(*[10000] * 10)
            self.assertEqual(run.call_count, 5)
        self.assertIn("gave up on bad.mp4", self.out.getvalue())
        self.assertFalse([n for _, _, fs in os.walk(self.path(".resolve")) for n in fs])
        make_clip(self.path("bad.mp4"))
        self.ticks(15, 30)
        self.assertEqual(len(self.imports()), 1)

    def test_refused_import_is_a_failure(self):
        self.resolve(accept=False)
        self.ticks(0)
        make_clip(self.path("a.mp4"))
        self.ticks(15, 30)
        self.assertIn("import failed", self.out.getvalue())

    def test_missing_folder_is_never_created(self):
        self.ticks(0)
        os.rmdir(self.dir)
        self.ticks(15, 15)
        self.assertFalse(os.path.exists(self.dir))
        self.assertEqual(self.out.getvalue().count("folder not found"), 1)
        os.mkdir(self.dir)
        make_clip(self.path("a.mp4"))
        self.ticks(15, 30)
        self.assertEqual(len(self.imports()), 1)

    def test_low_disk_space_waits(self):
        self.w = self.watcher(min_free_gb=10 ** 9)
        self.ticks(0)
        make_clip(self.path("a.mp4"))
        self.ticks(15, 30, 60, 60)
        self.assertFalse(os.path.exists(self.path(".resolve")))
        self.assertEqual(self.out.getvalue().count("low disk space"), 1)

    def test_unreadable_state_is_set_aside(self):
        os.makedirs(os.path.dirname(self.state))
        with open_(self.state, "w") as f:
            f.write("{broken")
        with contextlib.redirect_stdout(self.out):
            self.w = self.watcher()
        self.assertIn("set aside", self.out.getvalue())
        self.assertTrue([n for n in os.listdir(os.path.dirname(self.state)) if ".bad-" in n])


open_ = open  # setUp's resolve(open=...) shadows the builtin

if __name__ == "__main__":
    unittest.main()
