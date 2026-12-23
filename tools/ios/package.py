#!/usr/bin/env python3
"""Packages an iOS app. This only works on a Mac because we need codesign."""
import argparse
import plistlib
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


def write_plist(
    src: Path,
    dst: Path,
    executable: str,
    platform: str,
    min_os: str,
) -> None:
    with src.open("rb") as f:
        info = plistlib.load(f)
    info["CFBundleExecutable"] = executable
    info["CFBundleSupportedPlatforms"] = [platform]
    info["MinimumOSVersion"] = min_os
    with dst.open("wb") as f:
        plistlib.dump(info, f, fmt=plistlib.FMT_BINARY)


def write_zip(root: Path, out: Path) -> None:
    with zipfile.ZipFile(out, "w") as z:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            # Use the same timestamp for all files to get reproducible output.
            info = zipfile.ZipInfo(str(path.relative_to(root)),
                                   (1980, 1, 1, 0, 0, 0))
            info.external_attr = (0o100000 | (path.stat().st_mode & 0o777)) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, path.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--infoplist", type=Path, required=True)
    parser.add_argument("--app-name", required=True)
    parser.add_argument("--platform",
                        choices=("iPhoneOS", "iPhoneSimulator"),
                        required=True)
    parser.add_argument("--min-os", required=True)
    parser.add_argument("--resource", type=Path, action="append", default=[])
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Devices install apps from an IPA, a zip of the app in Payload/.
        parent = root / "Payload" if args.platform == "iPhoneOS" else root
        app = parent / f"{args.app_name}.app"
        app.mkdir(parents=True)
        binary = app / args.app_name
        shutil.copyfile(args.binary, binary)
        binary.chmod(0o755)
        for resource in args.resource:
            shutil.copyfile(resource, app / resource.name)
        write_plist(args.infoplist, app / "Info.plist", args.app_name,
                    args.platform, args.min_os)
        # The simulator on arm64 runs only signed code. Any signature will do.
        # For devices, sign the app again before you install it.
        subprocess.run(
            ["/usr/bin/codesign", "--force", "--sign", "-",
             str(app)],
            check=True,
        )
        write_zip(root, args.out)


if __name__ == "__main__":
    main()
