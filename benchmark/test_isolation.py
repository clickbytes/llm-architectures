import copy
import unittest
from pathlib import Path

from benchmark.isolation import check_staging, verify
from benchmark.test_changes import WorkspaceFixture


class StagingTests(WorkspaceFixture):
    def test_only_selected_sources_and_probe(self):
        check_staging(self.trial_dir)
        for directory in ("workspace", "public"):
            path = self.trial_dir / directory / "extra"
            path.touch()
            with self.assertRaises(SystemExit):
                check_staging(self.trial_dir)
            path.unlink()


class ContainerTests(unittest.TestCase):
    def setUp(self):
        self.trial = Path("stage")
        self.container = dict(
            Image="sha256:example", State={"Status": "created"},
            Config=dict(User="1000:1000", Cmd=["stockroom-test"]),
            HostConfig=dict(NetworkMode="none", IpcMode="private", Privileged=False,
                            ReadonlyRootfs=True, Tmpfs={"/tmp": "size=1536m,mode=1777"},
                            NanoCpus=2_000_000_000, Memory=4 * 1024**3, PidsLimit=256,
                            CapDrop=["ALL"], SecurityOpt=["no-new-privileges:true"]),
            Mounts=[dict(Type="bind", Destination="/workspace", Source=str(self.trial / "workspace"), RW=True),
                    dict(Type="bind", Destination="/opt/probe", Source=str(self.trial / "public"), RW=False)])

    def check(self, container):
        verify(container, self.trial, "sha256:example", "1000:1000")

    def test_expected_and_changed_runtime(self):
        self.check(self.container)
        with self.assertRaises(SystemExit):
            self.check(self.container | {"Config": self.container["Config"] | {"Entrypoint": ["custom"]}})
        with self.assertRaises(SystemExit):
            self.check(self.container | {"HostConfig": self.container["HostConfig"] | {"IpcMode": "container:other"}})
        for key, value in dict(NetworkMode="bridge", PidMode="host", IpcMode="host", Privileged=True,
                               ReadonlyRootfs=False, Tmpfs={}, NanoCpus=0, PidsLimit=0, Memory=0,
                               CapAdd=["CHOWN"], CapDrop=[], SecurityOpt=[]).items():
            changed = copy.deepcopy(self.container)
            changed["HostConfig"][key] = value
            with self.subTest(key=key), self.assertRaises(SystemExit):
                self.check(changed)

    def test_no_extra_mount_or_writable_probe(self):
        for mounts in (self.container["Mounts"] + [dict(Type="bind", Destination="/more", Source="x", RW=True)],
                       self.container["Mounts"][:1], [self.container["Mounts"][0],
                                                     self.container["Mounts"][1] | dict(RW=True)]):
            with self.assertRaises(SystemExit):
                self.check(self.container | dict(Mounts=mounts))
