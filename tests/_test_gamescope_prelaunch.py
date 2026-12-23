import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lutris import game as game_module
from lutris import runner_interpreter


class TestGamescopePrelaunch(unittest.TestCase):
    def launch(self, configuration, available=True):
        runner = Mock(name="wine", system_config=configuration)
        runner.name = "wine"
        runner.get_runtime.return_value = Mock(is_container=False)
        runner.get_library_paths.return_value = []
        runner.get_env.return_value = {"LUTRIS_GAMESCOPE_GAME_RES": "stale", "KEEP": "yes"}
        with (
            patch.object(runner_interpreter.system, "can_find_executable", return_value=available),
            patch.object(runner_interpreter, "get_runtime_env", return_value={}),
            patch.object(runner_interpreter, "get_gpus", return_value={}),
            patch.object(runner_interpreter.LINUX_SYSTEM, "gamemode_available", return_value=False),
        ):
            return runner_interpreter.get_launch_parameters(runner, {"command": ["game"]})

    def test_explicit_and_auto_resolutions(self):
        for config, game, output in [
            ({"gamescope_game_res": "1920X1080", "gamescope_output_res": "3840x2160"}, "1920x1080", "3840x2160"),
            ({}, "auto", "auto"),
            ({"gamescope_game_res": "Auto"}, "auto", "auto"),
        ]:
            with self.subTest(config=config):
                args, env = self.launch({"gamescope": True, **config})
                self.assertEqual(env["LUTRIS_GAMESCOPE_ENABLED"], "1")
                self.assertEqual(env["LUTRIS_GAMESCOPE_GAME_RES"], game)
                self.assertEqual(env["LUTRIS_GAMESCOPE_OUTPUT_RES"], output)
                self.assertEqual(env["KEEP"], "yes")
                self.assertEqual(args[0], "gamescope")
                if game == "auto":
                    self.assertNotIn("-w", args)
                else:
                    self.assertEqual(args[args.index("-w") + 1], "1920")
                    self.assertEqual(args[args.index("-h") + 1], "1080")

    def test_disabled_or_missing_binary_clears_stale_values(self):
        for enabled, available in ((False, True), (True, False)):
            with self.subTest(enabled=enabled, available=available):
                args, env = self.launch({"gamescope": enabled, "gamescope_game_res": "1920x1080"}, available)
                self.assertEqual(args, ["game"])
                self.assertEqual(env["LUTRIS_GAMESCOPE_ENABLED"], "0")
                self.assertEqual(env["LUTRIS_GAMESCOPE_GAME_RES"], "")

    def test_invalid_resolutions_are_rejected_before_argument_mutation(self):
        for val in ("invalid", "0x1080", "-1x1080", 17, "1920x1080;evil"):
            with self.subTest(value=val):
                args = ["game"]
                with self.assertRaises(ValueError):
                    runner_interpreter.get_gamescope_args(args, {"gamescope_game_res": val})
                self.assertEqual(args, ["game"])

    def test_real_prelaunch_subprocess_receives_resolution(self):
        _, env = self.launch({"gamescope": True, "gamescope_game_res": "1920x1080"})
        with tempfile.TemporaryDirectory() as location:
            target = Path(location) / "result.json"
            script = Path(location) / "capture.py"
            script.write_text(
                "import json, os, sys\n"
                "keys = ('LUTRIS_GAMESCOPE_ENABLED', 'LUTRIS_GAMESCOPE_GAME_RES', 'LUTRIS_GAMESCOPE_OUTPUT_RES')\n"
                "open(sys.argv[1], 'w').write(json.dumps({k: os.environ.get(k) for k in keys}))\n",
                encoding="utf-8",
            )
            command = shlex.join([sys.executable, str(script), str(target)])
            instance = SimpleNamespace(
                runner=SimpleNamespace(system_config={"prelaunch_command": command}),
                game_runtime_config={"env": env},
                find_working_dir=lambda: location,
            )
            game_module.Game.start_prelaunch_command(instance, wait_for_completion=True)
            self.assertEqual(
                json.loads(target.read_text()),
                {
                    "LUTRIS_GAMESCOPE_ENABLED": "1",
                    "LUTRIS_GAMESCOPE_GAME_RES": "1920x1080",
                    "LUTRIS_GAMESCOPE_OUTPUT_RES": "auto",
                },
            )

    def test_async_prelaunch_receives_same_environment(self):
        _, env = self.launch({"gamescope": True, "gamescope_game_res": "1920x1080"})
        instance = SimpleNamespace(
            runner=SimpleNamespace(system_config={"prelaunch_command": sys.executable}),
            game_runtime_config={"env": env},
            find_working_dir=lambda: "/tmp",
        )
        with patch.object(game_module, "MonitoredCommand") as command:
            game_module.Game.start_prelaunch_command(instance, wait_for_completion=False)
        self.assertEqual(command.call_args.kwargs["env"]["LUTRIS_GAMESCOPE_GAME_RES"], "1920x1080")
        command.return_value.start.assert_called_once()
