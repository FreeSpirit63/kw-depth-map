# KWDepthmapStudio - Creator and owner: Arthur Robert Schmitt.
"""Collect the license texts associated with a staged Windows build."""
import re
from importlib.metadata import distributions
from pathlib import Path
from shutil import copyfile
import sys


NOTICE_NAME = re.compile(r"^(?:licen[cs]e|notice|copyright|copying|authors|third.?party.?notices)"
                         r"(?:$|[ ._-])", re.IGNORECASE)
NOTICE_EXTENSIONS = {"", ".txt", ".md", ".rst", ".terms", ".apache", ".bsd", ".mit"}


def collect(runtime, compiler_license, output):
    output.mkdir(parents=True, exist_ok=True)
    packages = runtime / "Lib" / "site-packages"
    inventory = [
        "KWDepthmapStudio bundled runtime notices",
        f"CPython {sys.version.split()[0]}",
        "",
        "Package versions and declared license metadata",
    ]
    for distribution in sorted(distributions(path=[str(packages)]),
                               key=lambda entry: entry.metadata["Name"].lower()):
        license_text = distribution.metadata.get("License-Expression") or distribution.metadata.get("License")
        declared = (license_text or "").splitlines()
        detail = declared[0].strip() if len(declared) == 1 and len(declared[0]) < 120 else ""
        metadata = f" ({detail})" if detail else ""
        inventory.append(f"- {distribution.metadata['Name']} {distribution.version}{metadata}")

    inventory.extend(("", "Original paths of copied notices, relative to the runtime"))
    candidates = [runtime / "LICENSE.txt", *runtime.glob("tcl/**/*"), *packages.rglob("*")]
    for path in sorted(candidates):
        if (path.suffix.lower() not in NOTICE_EXTENSIONS or not NOTICE_NAME.match(path.name)
                or not path.is_file()):
            continue
        relative = path.relative_to(runtime)
        destination = output / "runtime" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        copyfile(path, destination)
        inventory.append(f"- {relative.as_posix()}")

    copyfile(compiler_license, output / "Inno-Setup-LICENSE.txt")
    (output / "Runtime-Inventory.txt").write_text("\n".join(inventory) + "\n", encoding="utf-8")


if __name__ == "__main__":
    collect(Path(sys.base_prefix), Path(sys.argv[1]), Path(sys.argv[2]))
