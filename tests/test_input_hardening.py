"""Regression tests for the two Semgrep findings: DTD-bearing POMs and non-HTTP delivery URLs."""

import unittest

from pruefstand.handoff import normalize_delivery_url
from pruefstand.manifest_inventory import maven_components

_POM_WITH_DOCTYPE = """<?xml version="1.0"?>
<!DOCTYPE project [
  <!ENTITY lol "lol">
]>
<project><dependencies><dependency>
  <groupId>g</groupId><artifactId>a</artifactId><version>1.0.0</version>
</dependency></dependencies></project>
"""

_POM_PLAIN = """<?xml version="1.0"?>
<project><dependencies><dependency>
  <groupId>g</groupId><artifactId>a</artifactId><version>1.0.0</version>
</dependency></dependencies></project>
"""


class MavenDtdRefusalTests(unittest.TestCase):
    def test_pom_with_doctype_or_entity_is_refused_before_parsing(self):
        with self.assertRaises(ValueError):
            maven_components(_POM_WITH_DOCTYPE)

    def test_plain_pom_still_parses(self):
        names = [item["name"] for item in maven_components(_POM_PLAIN)]
        self.assertTrue(names)


class DeliveryUrlSchemeTests(unittest.TestCase):
    def test_non_http_schemes_are_refused(self):
        for url in ("file://server/share/x", "ftp://example.com/x", "gopher://example.com/x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                normalize_delivery_url(url)

    def test_plain_http_to_public_host_is_refused(self):
        with self.assertRaises(ValueError):
            normalize_delivery_url("http://actor.example.com")

    def test_https_and_localhost_http_are_accepted(self):
        self.assertTrue(normalize_delivery_url("https://actor.example.com").startswith("https://"))
        self.assertTrue(normalize_delivery_url("http://localhost:8080").startswith("http://localhost"))


if __name__ == "__main__":
    unittest.main()
