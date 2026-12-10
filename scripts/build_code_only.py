"""Package tag-updater for the OCI Functions python312.ol9 managed runtime."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("architecture", choices=("x86_64", "aarch64"))
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    output = root / "tmp" / f"tag-updater-{args.architecture}.zip"
    output.parent.mkdir(exist_ok=True)

    # Oracle Linux 9 uses glibc 2.34. pip needs explicit older platform tags
    # when resolving wheels for a different platform.
    platforms = ["--platform", f"manylinux2014_{args.architecture}"]
    for version in range(34, 16, -1):
        platforms.extend(["--platform", f"manylinux_2_{version}_{args.architecture}"])

    with TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory)
        function = staging / "function"
        shutil.copytree(root / "src", function, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(
            [
                sys.executable, "-m", "pip", "install",
                "--requirement", str(root / "requirements-code-only.txt"),
                "--target", str(staging / "python"),
                "--python-version", "3.12",
                "--implementation", "cp",
                "--abi", "cp312",
                "--only-binary", ":all:",
                "--no-compile",
                *platforms,
            ],
            check=True,
        )

        archive = staging / output.name
        with ZipFile(archive, "w", ZIP_DEFLATED) as zip_file:
            for tree in (function, staging / "python"):
                for path in sorted(tree.rglob("*")):
                    if path.is_file():
                        zip_file.write(path, path.relative_to(staging))
        archive.replace(output)

    print(f"{output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
