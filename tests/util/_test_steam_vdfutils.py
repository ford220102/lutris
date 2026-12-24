from io import StringIO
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
