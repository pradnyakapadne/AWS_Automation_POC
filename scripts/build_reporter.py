"""Package pure-Python reporter and pinned AWS SDK dependencies into a Lambda zip."""
import importlib.util
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("boto3", "botocore", "s3transfer", "jmespath", "dateutil", "six", "urllib3", "tzdata")


def write_file(archive, path, name):
    entry = ZipInfo(name.replace("\\", "/"), (2026, 1, 1, 0, 0, 0))
    entry.compress_type = ZIP_DEFLATED
    entry.external_attr = 0o644 << 16
    archive.writestr(entry, path.read_bytes())


def add_directory(archive, directory, prefix):
    for path in sorted(directory.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            write_file(archive, path, f"{prefix}/{path.relative_to(directory).as_posix()}")


def main():
    output = ROOT / "build" / "reporter.zip"
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for module in ("src/__init__.py", "src/shared/__init__.py", "src/shared/runtime.py",
                       "rates/mumbai.json"):
            write_file(archive, ROOT / module, module)
        add_directory(archive, ROOT / "src/reporter", "src/reporter")
        for name in PACKAGES:
            spec = importlib.util.find_spec(name)
            if spec is None or not spec.origin:
                raise RuntimeError(f"Install hash-locked dependency {name}")
            origin = Path(spec.origin)
            if spec.submodule_search_locations:
                add_directory(archive, origin.parent, name)
            else:
                write_file(archive, origin, origin.name)
    print(f"{output.relative_to(ROOT)} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
