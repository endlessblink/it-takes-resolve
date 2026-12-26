"""Stand-in for Resolve's scripting module. FAKE_RESOLVE names a JSON file: {"open", "project", "accept"};
every import is appended to <that file>.imports."""
import json
import os

CONF = os.environ["FAKE_RESOLVE"]


class Folder:
    def __init__(self, name):
        self.name, self.subs = name, []

    def GetName(self):
        return self.name

    def GetSubFolderList(self):
        return self.subs


class Clip:
    def __init__(self, path):
        self.path = path

    def GetName(self):
        return os.path.basename(self.path)


class Pool:
    def __init__(self, conf):
        self.conf, self.root, self.trail = conf, Folder("Master"), []
        self.current = Folder("user folder")

    def GetRootFolder(self):
        return self.root

    def GetCurrentFolder(self):
        return self.current

    def SetCurrentFolder(self, folder):
        self.current = folder
        return True

    def AddSubFolder(self, parent, name):
        folder = Folder(name)
        parent.subs.append(folder)
        self.trail.append(name)
        return folder

    def ImportMedia(self, paths):
        if not self.conf["accept"]:
            return []
        self.imported = {"paths": paths, "bin": "/".join(self.trail)}
        return [Clip(p) for p in paths]


class Resolve:
    def __init__(self, conf):
        self.conf = conf

    def GetProjectManager(self):
        return self

    def GetCurrentProject(self):
        return self if self.conf["project"] else None

    def GetMediaPool(self):
        import atexit
        pool = Pool(self.conf)

        def record():
            if hasattr(pool, "imported"):
                with open(CONF + ".imports", "a") as f:
                    f.write(json.dumps({**pool.imported, "folder_after": pool.current.name}) + "\n")
        atexit.register(record)
        return pool


def scriptapp(_name):
    with open(CONF) as f:
        conf = json.load(f)
    return Resolve(conf) if conf["open"] else None
