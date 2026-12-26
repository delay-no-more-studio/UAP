"""Clear absolute, nul-terminated Blender 5.2 append-history paths on a release copy.
Written for the public T3 revision. Requires the zstandard Python module.
"""
from pathlib import Path
import re
import sys
import zstandard as zstd

source, destination = map(Path, sys.argv[1:3])
if destination.exists():
    raise ValueError("Choose a new destination")
with source.open("rb") as fh:
    data = zstd.ZstdDecompressor().stream_reader(fh).read()
assert data.startswith(b"BLENDER")
paths = set(re.findall(rb"(?i)(?:[A-Z]:[\\/]Users[\\/]|/tmp[\\/])[^\x00]{1,512}(?=\x00)", data))
for path in paths:
    name = path.replace(b"\\", b"/").rsplit(b"/", 1)[-1]
    if name not in (b"universal_aerobridge_uap.blend", b"J19_before_reference_underbody_live.blend", b"Documents"):
        raise ValueError("Unrecognized path, check the source file")
    relative = b"//" if name == b"Documents" else b"//" + name
    # Keep every field boundary and byte offset intact until Blender reopens it.
    data = data.replace(path+b"\0", relative.ljust(len(path)+1, b"\0"))
assert not re.search(rb'(?i)(?:[\\/]Users[\\/]|[\\/]home/|[\\/]Volumes/|[\\/]tmp[\\/]|[a-z]:[\\/]CodeBase|AppData[\\/]|[\w.+-]+@[\w.-]+\.(?:com|net|cn)|github_pat_|gh[pousr]_[a-z0-9]{30,})', data)
with destination.open('xb') as fh:
    fh.write(zstd.ZstdCompressor(level=5).compress(data))
print("Append history verified", len(paths), "distinct paths replaced")
