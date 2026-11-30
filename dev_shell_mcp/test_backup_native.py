"""Offline native Supervisor archive round trip using its pinned SecureTar walker.

No actual HA app or user data is used. Retain the image artifact by contract,
not a real container image; full Supervisor integration is a release gate.
"""
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch

import backup_hook as hook

try:
    from securetar import atomic_contents_add
except ImportError:
    atomic_contents_add = None


@unittest.skipUnless(atomic_contents_add, "install pinned securetar test dependency")
class NativeRoundTrip(unittest.TestCase):
    def test_paused_detached_sqlite_writer_native_archive_restore(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            data = root / "2bd78627_dev_shell_mcp"
            data.mkdir()
            (data / "workspace/git-remotes").mkdir(parents=True)
            (data / "workspace/meta-orchestrator-state").mkdir()
            # Use an actual self-contained bare repository, not a dummy file.
            repo = data / "workspace/git-remotes/local.git"
            subprocess.run(["git","init","--bare","--initial-branch=main",str(repo)],
                           check=True, stdout=subprocess.DEVNULL)
            checkout = root / "checkout"
            subprocess.run(["git","init","--initial-branch=main",str(checkout)],
                           check=True, stdout=subprocess.DEVNULL)
            (checkout / "checkpoint").write_text("local-only commit")
            def git(*args):
                subprocess.run(["git","-C",str(checkout),*args],check=True,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            git("add","checkpoint")
            git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-m","checkpoint")
            git("push",str(repo),"main")
            (data / "workspace/project").mkdir()
            (data / "workspace/project/build").write_bytes(b"discard")
            (data / "home/.t3/userdata").mkdir(parents=True)
            (data / "home/.t3/backups").mkdir()
            (data / "home/.t3/backups/old").write_bytes(b"discard")
            (data / "home/.t3/userdata/settings.json").write_text('{"fixture":true}')
            (data / "home/.t3/userdata/attachments").mkdir()
            (data / "home/.t3/userdata/attachments/a.bin").write_bytes(b"opaque")
            (data / "home/.local/bin").mkdir(parents=True)
            (data / "home/.local/bin/tool").write_bytes(b"offline runtime")
            # Preserve every checkout, including unpublished work; only known caches are excluded.
            (data / "workspace/project/unpublished").write_text("dirty source")
            cache = data / "workspace/v851se-yocto-cache/sstate-cache"
            cache.mkdir(parents=True)
            (cache / "generated").write_bytes(b"discard cache")
            (data / "home/.cargo/registry/cache").mkdir(parents=True)
            (data / "home/.cargo/registry/cache/crate").write_bytes(b"discard crate cache")
            (data / "home/.cargo/config.toml").write_text("synthetic config")
            db = data / "workspace/meta-orchestrator-state/control-plane.sqlite"
            ready = root / "writer-ready"
            child_code = """
import sqlite3, sys, time
from pathlib import Path
conn = sqlite3.connect(sys.argv[1])
conn.execute('PRAGMA journal_mode=WAL')
conn.execute('PRAGMA wal_autocheckpoint=0')
conn.execute('CREATE TABLE checkpoints(n INTEGER)')
conn.commit()
conn.execute('INSERT INTO checkpoints VALUES (42)')
conn.commit()
Path(sys.argv[2]).write_text('ready')
while True:
    conn.execute('INSERT INTO checkpoints VALUES (43)')
    conn.commit()
    time.sleep(.05)
"""
            # Detached provider session; still a descendant of the launcher.
            launcher_code = """
import subprocess, sys
child=subprocess.Popen([sys.executable, '-c', sys.argv[1], *sys.argv[2:]],start_new_session=True)
try:
    child.wait()
finally:
    child.terminate()
    child.wait()
"""
            parent = subprocess.Popen([sys.executable,"-c",launcher_code,child_code,str(db),str(ready)])
            pause = hook.Pause()
            children = set()
            try:
                until = time.monotonic()+5
                while not ready.exists() and time.monotonic()<until:
                    time.sleep(.025)
                self.assertTrue(ready.exists())
                children = hook.descendants(parent.pid,hook.process_tree()) - {parent.pid}
                self.assertTrue(children)
                with patch.object(hook,"DEV_UID",os.getuid()):
                    self.assertTrue(pause.tree(parent.pid,time.monotonic()+5))
                self.assertTrue(children <= pause.fds.keys())
                self.assertTrue(all(hook.process_stopped(pid) for pid in pause.fds))
                self.assertTrue(Path(str(db)+"-wal").exists())
                with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as conn:
                    before=conn.execute("SELECT count(*) FROM checkpoints").fetchone()[0]
                # Exact pinned Supervisor path matching and SecureTar walker.
                config = Path(__file__).with_name("config.yaml")
                patterns = [line.strip()[3:-1] for line in config.read_text().splitlines() if line.strip().startswith('- "')]
                def excluded(arcpath):
                    full=data/arcpath.relative_to("data")
                    return any(full.match(pattern) for pattern in patterns)
                meta=root/"meta";meta.mkdir()
                (meta/"addon.json").write_text('{"fixture":true}')
                (meta/"image.tar").write_bytes(b"stand-in for native offline image")
                output=root/"backup.tar"
                with tarfile.open(output,"w") as archive:
                    archive.add(meta,arcname=".")
                    atomic_contents_add(archive,data,file_filter=excluded,arcname="data")
                restored=root/"restored";restored.mkdir()
                with tarfile.open(output) as archive:
                    archive.extractall(restored,filter="tar")
                rd=restored/"data"
                self.assertTrue((rd/"workspace").exists())
                self.assertTrue((rd/"home/.t3/backups").exists())
                self.assertEqual((rd/"workspace/project/unpublished").read_text(),"dirty source")
                self.assertFalse((rd/"workspace/v851se-yocto-cache/sstate-cache").exists())
                self.assertFalse((rd/"home/.cargo/registry/cache").exists())
                self.assertEqual((rd/"home/.cargo/config.toml").read_text(),"synthetic config")
                self.assertTrue((restored/"image.tar").exists())
                self.assertEqual((rd/"home/.t3/userdata/attachments/a.bin").read_bytes(),b"opaque")
                self.assertTrue((rd/"home/.local/bin/tool").is_file())
                rdb=rd/"workspace/meta-orchestrator-state/control-plane.sqlite"
                with sqlite3.connect(rdb) as conn:
                    self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")
                    self.assertEqual(conn.execute("SELECT count(*) FROM checkpoints").fetchone()[0],before)
                clone=root/"offline-clone"
                subprocess.run(["git","clone","--no-local",str(rd/"workspace/git-remotes/local.git"),str(clone)],
                               check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                self.assertEqual((clone/"checkpoint").read_text(),"local-only commit")
                pause.resume()
                until=time.monotonic()+2
                while any(hook.process_stopped(pid) for pid in children) and time.monotonic()<until:
                    time.sleep(.025)
                self.assertFalse(any(hook.process_stopped(pid) for pid in children))
            finally:
                pause.resume()
                # Dispose only the fixture's children and launcher.
                for pid in children:
                    try:
                        os.kill(pid,15)
                    except ProcessLookupError:
                        pass
                parent.terminate()
                parent.wait(timeout=5)


if __name__=="__main__":
    unittest.main()
