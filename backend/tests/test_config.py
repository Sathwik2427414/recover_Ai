"""Config tests - all thresholds must be in config and match SPEC.md section 6 defaults."""
from app.config import settings


def test_all_thresholds_present():
    """SPEC.md section 6: all thresholds must be in config.py."""
    required = [
        "MATCH_SEMANTIC_MIN", "MATCH_CONFIRM_MIN", "MATCH_AMBIGUITY_GAP",
        "REPEAT_ESCALATE_AT", "CONTACT_DEBOUNCE_MINUTES",
        "RETRIEVAL_TOP_K", "RETRIEVAL_MIN_CONFIDENCE",
        "THREAD_FULL_LOAD_MAX_TOKENS",
        "SLA_HOURS_PAYMENT", "SLA_HOURS_DELIVERY", "SLA_SWEEP_MINUTES",
        "RETENTION_DAYS", "SESSION_TTL_MINUTES", "RATE_LIMIT_PER_MIN",
    ]
    for attr in required:
        assert hasattr(settings, attr), f"Missing threshold: {attr}"


def test_threshold_defaults_match_spec():
    """SPEC.md section 6 exact defaults."""
    assert settings.MATCH_SEMANTIC_MIN == 0.78
    assert settings.MATCH_CONFIRM_MIN == 0.85
    assert settings.MATCH_AMBIGUITY_GAP == 0.07
    assert settings.REPEAT_ESCALATE_AT == 3
    assert settings.CONTACT_DEBOUNCE_MINUTES == 10
    assert settings.RETRIEVAL_TOP_K == 6
    assert settings.RETRIEVAL_MIN_CONFIDENCE == 0.55
    assert settings.THREAD_FULL_LOAD_MAX_TOKENS == 3000
    assert settings.SLA_HOURS_PAYMENT == 24
    assert settings.SLA_HOURS_DELIVERY == 72
    assert settings.SLA_SWEEP_MINUTES == 15
    assert settings.RETENTION_DAYS == 365
    assert settings.SESSION_TTL_MINUTES == 60
    assert settings.RATE_LIMIT_PER_MIN == 20


def test_no_threshold_is_zero():
    """Thresholds should not be 0 (would disable features)."""
    assert settings.MATCH_SEMANTIC_MIN > 0
    assert settings.RETRIEVAL_MIN_CONFIDENCE > 0
    assert settings.REPEAT_ESCALATE_AT > 0


def test_embedding_dim():
    """SPEC.md section 4: bge-small-en-v1.5 outputs 384 dimensions."""
    assert settings.EMBEDDING_DIM == 384
