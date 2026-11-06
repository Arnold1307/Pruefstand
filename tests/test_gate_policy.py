import unittest
from pruefstand.gate_policy import GateResult, evaluate_gate


class GatePolicyTests(unittest.TestCase):
    def test_security_high_finding_with_evidence_blocks(self):
        findings = [
            {
                "rule_id": "hardcoded-secret",
                "category": "security",
                "severity": "high",
                "evidence": "api_key = '...' found on line 42",
            }
        ]
        result = evaluate_gate(findings)
        self.assertFalse(result.passed)
        self.assertGreaterEqual(len(result.reasons), 1)
        self.assertIn("hardcoded-secret", result.reasons[0])

    def test_finding_without_evidence_does_not_block(self):
        # A finding without evidence must not block (informative only)
        findings = [
            {
                "rule_id": "potential-secret",
                "category": "security",
                "severity": "high",
                "evidence": "",
            },
            {
                "rule_id": "unverified-issue",
                "category": "security",
                "severity": "critical",
                "evidence": None,
            },
        ]
        result = evaluate_gate(findings)
        self.assertTrue(result.passed)
        self.assertEqual(result.reasons, [])

    def test_non_security_category_does_not_block_by_default(self):
        findings = [
            {
                "rule_id": "type-warning",
                "category": "correctness",
                "severity": "high",
                "evidence": "Incompatible types in assignment",
            }
        ]
        result = evaluate_gate(findings)
        self.assertTrue(result.passed)
        self.assertEqual(result.reasons, [])

    def test_medium_or_low_severity_does_not_block(self):
        findings = [
            {
                "rule_id": "info-sec",
                "category": "security",
                "severity": "medium",
                "evidence": "Config file has default permissions",
            },
            {
                "rule_id": "low-sec",
                "category": "security",
                "severity": "low",
                "evidence": "Banner reveals version",
            },
        ]
        result = evaluate_gate(findings)
        self.assertTrue(result.passed)
        self.assertEqual(result.reasons, [])

    def test_custom_policy_customizes_blocking_and_allowlist(self):
        policy = {
            "block_categories": ["security", "compliance"],
            "block_severities": ["critical", "high"],
            "allow_rules": ["SEC-EXEMPT"],
            "require_evidence": True,
        }
        findings = [
            {
                "rule_id": "SEC-EXEMPT",
                "category": "security",
                "severity": "critical",
                "evidence": "Exempted rule finding",
            },
            {
                "rule_id": "COMP-001",
                "category": "compliance",
                "severity": "high",
                "evidence": "GPL component detected",
            },
        ]
        result = evaluate_gate(findings, policy=policy)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.reasons), 1)
        self.assertIn("COMP-001", result.reasons[0])
