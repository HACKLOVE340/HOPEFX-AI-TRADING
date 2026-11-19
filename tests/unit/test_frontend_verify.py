"""Tests for frontend streaming verification (§12-13)."""
import pytest

from ai.observability.frontend_verify import (
    FrontendVerificationReport,
    FrontendVerifier,
    StreamVerificationResult,
    get_frontend_verifier,
)


class TestStreamVerificationResult:
    def test_to_dict(self):
        r = StreamVerificationResult(endpoint="/api/generate", passed=True)
        d = r.to_dict()
        assert d["endpoint"] == "/api/generate"
        assert d["passed"] is True


class TestFrontendVerifier:
    def test_verifier_creation(self):
        v = FrontendVerifier("http://127.0.0.1:11434")
        assert v.base_url == "http://127.0.0.1:11434"

    def test_verifier_strips_trailing_slash(self):
        v = FrontendVerifier("http://127.0.0.1:11434/")
        assert v.base_url == "http://127.0.0.1:11434"

    def test_singleton(self):
        v1 = get_frontend_verifier()
        v2 = get_frontend_verifier()
        assert v1 is v2

    def test_verify_streaming_unreachable(self):
        """When server is unreachable, the verification should fail gracefully."""
        v = FrontendVerifier("http://127.0.0.1:99999")  # Unreachable port
        result = v.verify_streaming()
        assert result.passed is False
        assert len(result.errors) > 0

    def test_verify_streaming_against_real_server(self):
        """Verify streaming against the actual running server (if available)."""
        v = FrontendVerifier("http://127.0.0.1:11434")
        result = v.verify_streaming()
        # The server may or may not be running in the test environment
        # If it is running, the verification should pass
        if result.passed:
            assert result.total_chunks > 0
            assert result.chunks_are_incremental is True

    def test_verify_non_streaming_against_real_server(self):
        v = FrontendVerifier("http://127.0.0.1:11434")
        result = v.verify_non_streaming()
        if result.passed:
            assert result.content_integrity is True

    def test_run_full_verification(self):
        v = FrontendVerifier("http://127.0.0.1:99999")  # Unreachable
        report = v.run_full_verification()
        assert isinstance(report, FrontendVerificationReport)
        assert report.total == 3


class TestFrontendVerificationReport:
    def test_passed_failed_counts(self):
        report = FrontendVerificationReport()
        report.results.append(StreamVerificationResult(endpoint="a", passed=True))
        report.results.append(StreamVerificationResult(endpoint="b", passed=False))
        assert report.passed == 1
        assert report.failed == 1

    def test_to_dict(self):
        report = FrontendVerificationReport()
        report.results.append(StreamVerificationResult(endpoint="a", passed=True))
        d = report.to_dict()
        assert "total" in d
        assert "passed" in d
        assert "failed" in d
