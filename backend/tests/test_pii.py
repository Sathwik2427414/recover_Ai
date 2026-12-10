"""PII masking tests - SPEC.md section 10.1."""
from app.core.pii import mask_pii, PII_MASK


def test_masks_card_number():
    text = "My card is 4111 1111 1111 1111 and I need help"
    result = mask_pii(text)
    assert "4111 1111 1111 1111" not in result
    assert PII_MASK in result


def test_masks_email():
    text = "Contact me at john.doe@example.com please"
    result = mask_pii(text)
    assert "john.doe@example.com" not in result
    assert PII_MASK in result


def test_does_not_mask_order_id():
    """Order IDs must NOT be masked - they are trusted identifiers."""
    text = "My order is ORD-123456"
    result = mask_pii(text)
    assert "ORD-123456" in result


def test_does_not_mask_payment_id():
    text = "My payment is PAY-1001"
    result = mask_pii(text)
    assert "PAY-1001" in result


def test_original_text_unchanged():
    """The function must not mutate its input."""
    original = "Call me at 9876543210"
    original_copy = original
    result = mask_pii(original)
    assert original == original_copy
    assert result != original
