from io import BytesIO, StringIO, TextIOWrapper
from unittest import TestCase

from lutris.util.steam.vdfutils import vdf_parse_with_status


class TestVdfStructuralStatus(TestCase):
    def test_valid_nested_objects_and_quoted_braces(self):
        content = '"root" { "nested" { "name" "brace { } and \\"quote\\"" } }'
        parsed, complete = vdf_parse_with_status(StringIO(content))
        self.assertTrue(complete)
        self.assertEqual(parsed, {"root": {"nested": {"name": 'brace { } and "quote"'}}})

    def test_trailing_root_and_comments(self):
        parsed, complete = vdf_parse_with_status(
            StringIO('\ufeff// Steam configuration\n"first" {"value" "1"}\n"second" {}\n')
        )
        self.assertTrue(complete)
        self.assertEqual(parsed, {"first": {"value": "1"}, "second": {}})

    def test_partial_nested_block_is_preserved(self):
        parsed, complete = vdf_parse_with_status(StringIO('"root" { "0" { "path" "/a" } "1'))
        self.assertFalse(complete)
        self.assertEqual(parsed, {"root": {"0": {"path": "/a"}}})

    def test_missing_value_unexpected_braces_and_duplicate_keys_are_incomplete(self):
        for text in ('"root" {"key"}', '"root" {"key" "value"}}', '"root" {"key" "a" "key" "b"}'):
            with self.subTest(text=text):
                self.assertFalse(vdf_parse_with_status(StringIO(text))[1])

    def test_case_colliding_scalar_and_object_keys_are_incomplete(self):
        for text in ('"root" {"path" "/a" "Path" "/b"}', '"root" {"path" {} "PATH" "/b"}'):
            with self.subTest(text=text):
                parsed, complete = vdf_parse_with_status(StringIO(text))
                self.assertFalse(complete)
                self.assertEqual(len(parsed["root"]), 2)

    def test_strict_stream_preserves_complete_lines_before_decode_failure(self):
        prefix = b'"root" {\n"0" {"path" "/a"}\n' + b"\n" * 16384
        with TextIOWrapper(BytesIO(prefix + b'\xff"1" {"path" "/unsafe"} }'), encoding="utf-8") as stream:
            parsed, complete = vdf_parse_with_status(stream)
        self.assertFalse(complete)
        self.assertEqual(parsed, {"root": {"0": {"path": "/a"}}})

    def test_surrogateescape_prefix_never_returns_malformed_token_or_suffix(self):
        data = b'"root" {"0" {"path" "/a"} "1" {"path" "/bad\xff"} "2" {"path" "/unsafe"}}'
        with TextIOWrapper(BytesIO(data), encoding="utf-8", errors="surrogateescape") as stream:
            parsed, complete = vdf_parse_with_status(stream)
        self.assertFalse(complete)
        self.assertEqual(parsed, {"root": {"0": {"path": "/a"}, "1": {}}})

    def test_valid_case_variants_in_separate_objects_are_not_duplicates(self):
        parsed, complete = vdf_parse_with_status(StringIO('"root" {"0" {"Path" "/a"} "1" {"path" "/b"}}'))
        self.assertTrue(complete)
        self.assertEqual(parsed, {"root": {"0": {"Path": "/a"}, "1": {"path": "/b"}}})
