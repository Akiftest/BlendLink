"""Build both offline installers from an explicit list of redistributable files."""
from pathlib import Path
import ast
import gzip
import hashlib
import io
import json
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
output = ROOT / "dist"
output.mkdir(exist_ok=True)
unity = ROOT / "unity"
addon = ROOT / "blender" / "blendlink.py"
tree = ast.parse(addon.read_text(encoding="utf-8"))
info = next(ast.literal_eval(n.value) for n in tree.body
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "bl_info")
package = json.loads((unity / "package.json").read_text(encoding="utf-8"))
version = package["version"]
assert version == ".".join(map(str, info["version"]))
assert package["name"] == "com.akiftest.blendlink"

blender_file = output / f"BlendLink-Blender-{version}.zip"
contents = {"blendlink/__init__.py": addon.read_bytes(),
            "blendlink/COPYING": (addon.parent / "COPYING").read_bytes()}
with zipfile.ZipFile(blender_file, "w") as archive:
    for name, data in contents.items():
        file = zipfile.ZipInfo(name)
        file.create_system = 3
        file.external_attr = 0o100644 << 16
        archive.writestr(file, data)
with zipfile.ZipFile(blender_file) as archive:
    assert archive.testzip() is None and set(archive.namelist()) == set(contents)
    for name, data in contents.items():
        assert archive.read(name) == data

tarball = output / f"com.akiftest.blendlink-{version}.tgz"
expected = {}
for f in sorted(unity.rglob("*"), key=lambda p: p.as_posix()):
    assert not f.is_symlink()
    if f.name != "package.json" and f.suffix != ".meta":
        assert f.with_name(f.name + ".meta").is_file(), f"Missing meta for {f}"
    if f.is_file():
        assert f.suffix in {".cs", ".json", ".asmdef", ".meta", ".md"}, f
        expected["package/" + f.relative_to(unity).as_posix()] = f.read_bytes()
with tarball.open("wb") as file:
    with gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0, compresslevel=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for name, raw in expected.items():
                member = tarfile.TarInfo(name)
                member.size = len(raw)
                tar.addfile(member, io.BytesIO(raw))
with tarfile.open(tarball) as tar:
    assert set(tar.getnames()) == set(expected)
    for member in tar:
        assert member.isfile() and tar.extractfile(member).read() == expected[member.name]

lines = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
         for p in (blender_file, tarball)]
(output / "SHA256SUMS.txt").write_bytes("".join(lines).encode("ascii"))
print("".join(lines), end="")
