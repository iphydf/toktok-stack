#!/usr/bin/env python3
"""Signs an iOS app with your own certificate and installs it on your iPhone.

Apple only lets you sign apps with your own app IDs. Use the same app ID every
time. With another one, you get a second copy of the app without your data.
Pass it once with --app-id. After that, it's in ~/.config/toktok/ios.json.

Xcode must have a provisioning profile for the app ID and for the one of each
extension. Apps for the simulator are installed there without signing.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG = Path.home() / ".config/toktok/ios.json"
PROFILE_DIRS = (
    "Library/Developer/Xcode/UserData/Provisioning Profiles",
    "Library/MobileDevice/Provisioning Profiles",
)


@dataclass(frozen=True)
class Profile:
    path: Path
    name: str
    team: str
    # Can end with a "*".
    app_id: str
    entitlements: dict[str, Any]
    # codesign finds certificates by their SHA-1.
    certificates: frozenset[str]
    expires: datetime.datetime

    def matches(self, app_id: str) -> bool:
        if self.app_id.endswith("*"):
            return app_id.startswith(self.app_id[:-1])
        return app_id == self.app_id


def parse_profile(path: Path, info: dict[str, Any]) -> Profile:
    entitlements = info["Entitlements"]
    team, app_id = entitlements["application-identifier"].split(".", 1)
    return Profile(
        path=path,
        name=info["Name"],
        team=team,
        app_id=app_id,
        entitlements=entitlements,
        certificates=frozenset(
            hashlib.sha1(cert).hexdigest().upper()
            for cert in info["DeveloperCertificates"]),
        expires=info["ExpirationDate"],
    )


def choose_profile(
    profiles: list[Profile],
    app_id: str,
    identities: set[str],
    now: datetime.datetime,
) -> Profile:
    usable = [
        p for p in profiles if p.matches(app_id) and p.expires > now
        and p.certificates & identities
    ]
    if not usable:
        known = "\n".join(
            f"  {p.app_id} ({p.name}, until {p.expires:%Y-%m-%d})"
            for p in profiles) or "  none"
        raise SystemExit(f"No provisioning profile for {app_id}.\n"
                         f"Profiles on this Mac:\n{known}")
    # A wildcard profile can't have push notifications.
    return max(usable, key=lambda p: (not p.app_id.endswith("*"), p.expires))


def new_app_id(old: str, old_main: str, new_main: str) -> str:
    """Return the app ID for an app or one of its extensions."""
    if old != old_main and not old.startswith(old_main + "."):
        raise SystemExit(f"{old} doesn't belong to {old_main}")
    return new_main + old[len(old_main):]


def make_entitlements(
    profile: Profile,
    app_id: str,
    extensions: list[str],
) -> dict[str, Any]:
    entitlements = dict(profile.entitlements)
    entitlements["application-identifier"] = f"{profile.team}.{app_id}"
    # iOS saves new items in the first group, so that must be the one of the
    # app. Extensions can't read the items of the app.
    entitlements["keychain-access-groups"] = [
        f"{profile.team}.{i}" for i in [app_id, *extensions]
    ]
    return entitlements


def run(*args: str | Path) -> bytes:
    return subprocess.run(args, check=True, stdout=subprocess.PIPE).stdout


def read_profiles() -> list[Profile]:
    return [
        parse_profile(
            path, plistlib.loads(run("security", "cms", "-D", "-i", path)))
        for d in PROFILE_DIRS
        for path in sorted((Path.home() / d).glob("*.mobileprovision"))
    ]


def read_identities() -> set[str]:
    out = run("security", "find-identity", "-v", "-p", "codesigning").decode()
    return set(re.findall(r"\b[0-9A-F]{40}\b", out))


def read_plist(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        info: dict[str, Any] = plistlib.load(f)
        return info


def sign(app: Path, new_main: str, tmp: Path) -> None:
    profiles, identities = read_profiles(), read_identities()
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    old_main = read_plist(app / "Info.plist")["CFBundleIdentifier"]
    extensions = sorted(app.glob("PlugIns/*.appex"))

    def app_id(bundle: Path) -> str:
        old = read_plist(bundle / "Info.plist")["CFBundleIdentifier"]
        return new_app_id(old, old_main, new_main)

    extension_ids = [app_id(e) for e in extensions]
    # Sign from the inside out, because a signature covers everything inside.
    for bundle in [*extensions, app]:
        bundle_id = app_id(bundle)
        profile = choose_profile(profiles, bundle_id, identities, now)
        identity = min(profile.certificates & identities)
        print(f"Signing {bundle.name} as {bundle_id} with {profile.name}")
        info = read_plist(bundle / "Info.plist")
        info["CFBundleIdentifier"] = bundle_id
        with (bundle / "Info.plist").open("wb") as f:
            plistlib.dump(info, f, fmt=plistlib.FMT_BINARY)
        (bundle / "embedded.mobileprovision").write_bytes(
            profile.path.read_bytes())
        entitlements = tmp / "entitlements.plist"
        with entitlements.open("wb") as f:
            plistlib.dump(
                make_entitlements(profile, bundle_id,
                                  extension_ids if bundle == app else []), f)
        for code in sorted((bundle / "Frameworks").glob("*")):
            run("codesign", "--force", "--sign", identity, code)
        run("codesign", "--force", "--sign", identity, "--entitlements",
            entitlements, bundle)


def find_device(tmp: Path, name: str | None) -> tuple[str, str]:
    """Return the identifier and the name of the iPhone."""
    out = tmp / "devices.json"
    run("xcrun", "devicectl", "list", "devices", "--json-output", out)
    phones = {
        d["deviceProperties"]["name"]: d["identifier"]
        for d in json.loads(out.read_text())["result"]["devices"]
        if d["hardwareProperties"].get("platform") == "iOS"
        and d["connectionProperties"].get("pairingState") == "paired"
    }
    if name is not None:
        phones = {n: i for n, i in phones.items() if n == name}
    if len(phones) != 1:
        raise SystemExit("Pass one of these with --device: " +
                         (", ".join(phones) or "no iPhone found"))
    [(found, identifier)] = phones.items()
    return identifier, found


def remember_app_id(old: str, new: str | None) -> str:
    config = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    if new is None:
        if old not in config:
            raise SystemExit(
                f"Pass your own app ID for {old} with --app-id. If the app is"
                " already on your iPhone, use the same ID as there. This lists"
                " them: xcrun devicectl device info apps --device NAME")
        return str(config[old])
    if config.get(old, new) != new:
        raise SystemExit(f"{old} was {config[old]} before. Change {CONFIG} if"
                         " you really want a second copy of the app.")
    config[old] = new
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
    return new


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("app", type=Path, help="an .ipa or a zip of an .app")
    parser.add_argument("--app-id", help="your own app ID for this app")
    parser.add_argument("--device", help="name of the iPhone, if you have many")
    args = parser.parse_args()
    src = Path(os.environ.get("BUILD_WORKING_DIRECTORY", ".")) / args.app

    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        # Unlike Python's zipfile, ditto keeps symlinks and file modes.
        run("ditto", "-x", "-k", src, tmp / "app")
        for_phone = (tmp / "app/Payload").is_dir()
        [app] = (tmp / "app").glob("Payload/*.app" if for_phone else "*.app")
        if not for_phone:
            run("xcrun", "simctl", "install", "booted", app)
            print(f"Installed {app.name} in the simulator")
            return
        old = read_plist(app / "Info.plist")["CFBundleIdentifier"]
        device, device_name = find_device(tmp, args.device)
        sign(app, remember_app_id(old, args.app_id), tmp)
        run("xcrun", "devicectl", "device", "install", "app", "--device",
            device, app)
        print(f"Installed {app.name} on {device_name}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Failed: {' '.join(map(str, e.cmd))}")
