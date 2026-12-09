"""Crypto: AES-GCM round-trip, blind-index determinism, masking by tier."""
from pulsetrack.security import masking
from pulsetrack.security.crypto import FieldCrypto


def _crypto():
    return FieldCrypto(b"\x01" * 32)


def test_encrypt_decrypt_round_trip():
    c = _crypto()
    blob = c.encrypt("user-12345")
    assert isinstance(blob, bytes)
    assert blob != b"user-12345"
    assert c.decrypt(blob) == "user-12345"


def test_encrypt_is_nondeterministic_but_decrypts_same():
    c = _crypto()
    a = c.encrypt("same-value")
    b = c.encrypt("same-value")
    assert a != b  # random nonce per encryption
    assert c.decrypt(a) == c.decrypt(b) == "same-value"


def test_blind_index_is_deterministic_and_equal():
    c = _crypto()
    assert c.blind_index("alice") == c.blind_index("alice")
    assert c.blind_index("alice") != c.blind_index("bob")


def test_blind_index_differs_across_keys():
    a = FieldCrypto(b"\x01" * 32).blind_index("alice")
    b = FieldCrypto(b"\x02" * 32).blind_index("alice")
    assert a != b


def test_none_passthrough():
    c = _crypto()
    assert c.encrypt(None) is None
    assert c.decrypt(None) is None
    assert c.blind_index(None) is None


def test_masking_full_tier_sees_raw():
    assert masking.mask_value("device-1234", view_tier=3) == "device-1234"


def test_masking_low_tier_keeps_prefix_and_suffix():
    # Documented format: prefix••••suffix (head + bullets + tail).
    # "device-1234" (len 11), head=4 keep=4 -> "devi" + "•••" + "1234".
    masked = masking.mask_value("device-1234", view_tier=1, keep=4)
    assert masked == "devi•••1234"
    assert masked.startswith("devi")
    assert masked.endswith("1234")
    assert "•" in masked
    # The full original sensitive value must never appear in the masked output.
    assert "device-1234" not in masked


def test_masking_short_value_fully_masked():
    # Too short to expose both a head and a tail -> fully masked.
    assert masking.mask_value("ab", view_tier=1, keep=4) == "••"


def test_mask_properties_only_strings():
    props = {"name": "secretvalue", "count": 7}
    out = masking.mask_properties(props, view_tier=1)
    assert out["count"] == 7
    # 'secretvalue' (len 11), head=4 keep=4 -> 'secr' + '•••' + 'alue'.
    assert out["name"] == "secr•••alue"
    assert "secretvalue" not in out["name"]
