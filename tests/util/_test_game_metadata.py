import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lutris.gui.config import game_info_box
from lutris.util.game_metadata import normalize_public_game_metadata


class TestGameMetadata(unittest.TestCase):
    def test_selects_public_fields_without_mutation(self):
        original = {
            "year": 2024,
            "publisher": " Test Publisher ",
            "developer": "Studio",
            "genres": [{"name": "RPG"}, {"name": "RPG"}, {"name": "Action"}],
            "notes": "keep private",
            "wiki": "javascript:example",
        }
        before = copy.deepcopy(original)
        self.assertEqual(
            normalize_public_game_metadata(original),
            {"year": 2024, "publisher": "Test Publisher", "developer": "Studio", "genres": ["RPG", "Action"]},
        )
        self.assertEqual(original, before)

    def test_missing_and_invalid_fields(self):
        self.assertEqual(normalize_public_game_metadata(None), {})
        self.assertEqual(
            normalize_public_game_metadata(
                {"year": True, "publisher": [], "developer": "", "genres": [{"name": 42}, "bad"]}
            ),
            {},
        )

    def test_bounds_and_literal_text(self):
        result = normalize_public_game_metadata(
            {"publisher": "P" * 400, "developer": "<b>Literal</b>", "genres": [{"name": str(i)} for i in range(200)]}
        )
        self.assertEqual(len(result["publisher"]), 127)
        self.assertEqual(result["developer"], "<b>Literal</b>")
        self.assertEqual(len(result["genres"]), 20)

    def test_click_fetches_on_demand_and_renders_plain_text(self):
        instance = SimpleNamespace(slug="sample", metadata_button=Mock(), metadata_summary=Mock(), _metadata_request=0)
        with patch.object(game_info_box, "AsyncCall") as async_call:
            game_info_box.GameInfoBox._fetch_public_metadata(instance, None)
            function, callback, slug = async_call.call_args.args
            self.assertIs(function, game_info_box.get_game_details)
            self.assertEqual(slug, "sample")
            callback({"publisher": "<i>Literal</i>", "genres": [{"name": "RPG"}]}, None)
        instance.metadata_button.set_sensitive.assert_any_call(False)
        instance.metadata_button.set_sensitive.assert_any_call(True)
        instance.metadata_summary.set_text.assert_called_with("Publisher: <i>Literal</i>\nGenres: RPG")
        instance.metadata_summary.set_markup.assert_not_called()

    def test_old_response_does_not_replace_current_game_metadata(self):
        instance = SimpleNamespace(slug="old", metadata_button=Mock(), metadata_summary=Mock(), _metadata_request=0)
        with patch.object(game_info_box, "AsyncCall") as async_call:
            game_info_box.GameInfoBox._fetch_public_metadata(instance, None)
            _, callback, _ = async_call.call_args.args
            instance.slug = "new"
            callback({"publisher": "Old Publisher"}, None)
        instance.metadata_summary.set_text.assert_called_with("Game changed; fetch metadata again.")

    def test_api_platforms_are_displayed_without_assuming_multiplayer(self):
        data = {"platforms": [{"name": "Linux"}, {"name": "Windows"}], "co_op": True}
        self.assertEqual(normalize_public_game_metadata(data), {"platforms": ["Linux", "Windows"]})

    def test_explicitly_unpublished_game_metadata_is_not_shown(self):
        self.assertEqual(normalize_public_game_metadata({"is_public": False, "year": 2026}), {})

    def test_changing_slug_clears_previous_metadata(self):
        instance = SimpleNamespace(
            slug="old",
            slug_entry=Mock(),
            slug_change_button=Mock(),
            metadata_summary=Mock(),
            metadata_button=Mock(),
            refresh_all_images_cb=Mock(),
            _metadata_request=0,
        )
        instance.slug_entry.get_text.return_value = "new"
        with patch.object(game_info_box, "AsyncCall"):
            game_info_box.GameInfoBox.change_game_slug(instance)
        instance.metadata_summary.set_text.assert_called_with("Game changed; fetch metadata again.")

    def test_out_of_order_response_cannot_override_new_request(self):
        instance = SimpleNamespace(slug="old", metadata_button=Mock(), metadata_summary=Mock(), _metadata_request=0)
        with patch.object(game_info_box, "AsyncCall") as async_call:
            game_info_box.GameInfoBox._fetch_public_metadata(instance, None)
            _, first, _ = async_call.call_args.args
            instance.slug = "new"
            game_info_box.GameInfoBox._fetch_public_metadata(instance, None)
            _, second, _ = async_call.call_args.args
            second({"platforms": [{"name": "Linux"}]}, None)
            first({"publisher": "Old Publisher"}, None)
        instance.metadata_summary.set_text.assert_called_with("Platforms: Linux")
