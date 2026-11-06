"""JSON shape checks for the DataLayer Redis cache boundary."""

from data_layer.cache.redis_store import _decode_float_object, _decode_json_object


def test_json_object_decoder_accepts_string_keyed_objects() -> None:
    assert _decode_json_object('{"mid": 1.5}') == {"mid": 1.5}


def test_json_object_decoder_rejects_non_object_payloads() -> None:
    assert _decode_json_object('[{"mid": 1.5}]') is None


def test_float_object_decoder_preserves_numeric_values() -> None:
    assert _decode_float_object('{"rate": 1, "score": 0.5}') == {"rate": 1, "score": 0.5}


def test_float_object_decoder_rejects_boolean_values() -> None:
    assert _decode_float_object('{"rate": true}') is None
