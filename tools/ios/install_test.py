import datetime
import unittest
from pathlib import Path

import install

NOW = datetime.datetime(2027, 1, 2)
CERT = b"certificate"
OTHER_IDENTITY = "0" * 40


def profile(app_id: str, expires: datetime.datetime) -> install.Profile:
    return install.parse_profile(
        Path(f"{app_id}.mobileprovision"), {
            "Name": app_id,
            "Entitlements": {
                "application-identifier": f"TEAM.{app_id}",
                "aps-environment": "development",
                "keychain-access-groups": ["TEAM.*"],
            },
            "DeveloperCertificates": [CERT],
            "ExpirationDate": expires,
        })


class InstallTest(unittest.TestCase):

    def setUp(self) -> None:
        self.wildcard = profile("me.*", NOW + datetime.timedelta(days=300))
        self.exact = profile("me.app", NOW + datetime.timedelta(days=5))
        self.expired = profile("me.old", NOW - datetime.timedelta(days=1))
        self.identities = set(self.exact.certificates)

    def choose(self, app_id: str, identities: set[str]) -> install.Profile:
        return install.choose_profile(
            [self.wildcard, self.exact, self.expired], app_id, identities, NOW)

    def test_prefers_the_profile_of_the_app(self) -> None:
        self.assertEqual(self.choose("me.app", self.identities), self.exact)
        self.assertEqual(self.choose("me.app.push", self.identities),
                         self.wildcard)
        self.assertEqual(self.choose("me.old", self.identities), self.wildcard)

    def test_needs_a_matching_profile_and_certificate(self) -> None:
        with self.assertRaises(SystemExit):
            self.choose("you.app", self.identities)
        with self.assertRaises(SystemExit):
            self.choose("me.app", {OTHER_IDENTITY})

    def test_extensions_keep_their_suffix(self) -> None:
        self.assertEqual(install.new_app_id("a.b", "a.b", "me.app"), "me.app")
        self.assertEqual(install.new_app_id("a.b.push", "a.b", "me.app"),
                         "me.app.push")
        with self.assertRaises(SystemExit):
            install.new_app_id("a.bc", "a.b", "me.app")

    def test_only_the_app_reads_the_keychain_of_extensions(self) -> None:
        app = install.make_entitlements(self.exact, "me.app", ["me.app.push"])
        self.assertEqual(app["application-identifier"], "TEAM.me.app")
        self.assertEqual(app["keychain-access-groups"],
                         ["TEAM.me.app", "TEAM.me.app.push"])
        self.assertEqual(app["aps-environment"], "development")
        push = install.make_entitlements(self.wildcard, "me.app.push", [])
        self.assertEqual(push["keychain-access-groups"], ["TEAM.me.app.push"])


if __name__ == "__main__":
    unittest.main()
