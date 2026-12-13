import base64
import fcntl
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import play


class _AudioPlayerTest(unittest.TestCase):
    def test_wsl_uses_windows_ffplay_with_converted_plugin_path(self) -> None:
        executable_paths = {
            "ffplay.exe": "/mnt/c/ffmpeg/bin/ffplay.exe",
            "wslpath": "/usr/bin/wslpath",
        }

        def executable_path(name: str) -> str | None:
            return executable_paths.get(name)

        windows_sound_path = "\\\\wsl.localhost\\Ubuntu\\plugin\\sounds\\06.mp3"
        conversion = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=windows_sound_path + "\r\n",
            stderr="",
        )
        directory = tempfile.TemporaryDirectory(prefix="hiho_herdr_player_test_")
        self.addCleanup(directory.cleanup)
        sound_path = Path(directory.name) / "通知音 with spaces.mp3"
        sound_path.write_bytes(b"fixture")

        with (
            patch.object(play.sys, "platform", "linux"),
            patch.object(
                play.platform,
                "release",
                return_value="5.15.0-microsoft-standard-WSL2",
            ),
            patch.object(play.shutil, "which", side_effect=executable_path),
            patch.object(play.subprocess, "run", return_value=conversion) as run,
        ):
            audio_player = play._resolve_audio_player(play._notification_platform())
            command = audio_player.command(sound_path)

        self.assertEqual(
            command,
            [
                "/mnt/c/ffmpeg/bin/ffplay.exe",
                "-nodisp",
                "-autoexit",
                "-nostats",
                "-loglevel",
                "error",
                windows_sound_path,
            ],
        )
        run.assert_called_once_with(
            [
                "/usr/bin/wslpath",
                "-w",
                str(sound_path.resolve(strict=True)),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=play.PATH_CONVERSION_TIMEOUT_SECONDS,
        )

    def test_linux_uses_local_ffplay(self) -> None:
        with (
            patch.object(play.sys, "platform", "linux"),
            patch.object(play.platform, "release", return_value="6.8.0-generic"),
            patch.object(
                play.shutil,
                "which",
                return_value="/usr/bin/ffplay",
            ),
        ):
            audio_player = play._resolve_audio_player(play._notification_platform())
            command = audio_player.command(Path("/plugin/sounds/01.mp3"))

        self.assertEqual(
            command,
            [
                "/usr/bin/ffplay",
                "-nodisp",
                "-autoexit",
                "-nostats",
                "-loglevel",
                "error",
                "/plugin/sounds/01.mp3",
            ],
        )

    def test_macos_uses_afplay(self) -> None:
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(
                play.shutil,
                "which",
                return_value="/usr/bin/afplay",
            ),
        ):
            audio_player = play._resolve_audio_player(play._notification_platform())
            command = audio_player.command(Path("/plugin/sounds/01.mp3"))

        self.assertEqual(
            command,
            ["/usr/bin/afplay", "/plugin/sounds/01.mp3"],
        )

    def test_missing_player_raises_error(self) -> None:
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.shutil, "which", return_value=None),
            self.assertRaisesRegex(FileNotFoundError, "afplay"),
        ):
            play._resolve_audio_player(play._notification_platform())


class _NotificationTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="hiho_herdr_notification_test_")
        self.addCleanup(directory.cleanup)
        self._plugin_root = Path(directory.name) / "通知プラグイン with spaces"
        self._sounds = self._plugin_root / "sounds"
        self._sounds.mkdir(parents=True)
        for name in play.SOUND_FILE_NAMES:
            (self._sounds / name).write_bytes(b"fixture")
        self._state_dir = Path(directory.name) / "state"
        self._state_dir.mkdir()
        self._state_path = self._state_dir / "state.json"
        self._initial_state = {
            "version": play.PLUGIN_STATE_VERSION,
            "playlist": list(play.SOUND_FILE_NAMES),
            "remaining": ["02.mp3", "03.mp3"],
            "last_played": "01.mp3",
            "pane_statuses": {"pane-1": "working"},
        }
        self._state_path.write_text(json.dumps(self._initial_state), encoding="utf-8")
        environment = patch.dict(
            os.environ,
            {
                "HERDR_PLUGIN_ROOT": str(self._plugin_root),
                "HERDR_PLUGIN_STATE_DIR": str(self._state_dir),
            },
        )
        environment.start()
        self.addCleanup(environment.stop)

    def _run_event(self, event_name: str, data: dict[str, str]) -> None:
        event_type = event_name.replace(".", "_")
        event = {"event": event_type, "data": {"type": event_type, **data}}
        with (
            patch.object(play.sys, "argv", ["play.py", "event"]),
            patch.dict(
                os.environ,
                {
                    "HERDR_PLUGIN_EVENT": event_name,
                    "HERDR_PLUGIN_EVENT_JSON": json.dumps(event),
                },
            ),
        ):
            play.main()

    def _set_status(self, status: str) -> None:
        self._run_event(
            "pane.agent_status_changed",
            {"pane_id": "pane-1", "agent_status": status},
        )

    def _read_state(self) -> dict[str, object]:
        return json.loads(self._state_path.read_text(encoding="utf-8"))

    def test_call_suppresses_notifications_without_consuming_the_next_sound(
        self,
    ) -> None:
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.time, "sleep"),
            patch.object(play.shutil, "which", return_value="/usr/bin/afplay"),
            patch.object(
                play.macos_input, "has_active_call_input", return_value=True
            ) as active,
            patch.object(play.subprocess, "run") as run,
        ):
            for status in ("done", "blocked"):
                self._set_status(status)
                self.assertEqual(
                    self._read_state(),
                    self._initial_state | {"pane_statuses": {"pane-1": status}},
                )
                run.assert_not_called()

            active.return_value = False
            self._set_status("blocked")
            run.assert_not_called()
            self._set_status("done")

        self.assertEqual(
            self._read_state(),
            self._initial_state
            | {
                "remaining": ["03.mp3"],
                "last_played": "02.mp3",
                "pane_statuses": {"pane-1": "done"},
            },
        )
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0], ["/usr/bin/afplay", str(self._sounds / "02.mp3")]
        )

    def test_missing_macos_process_list_reports_and_plays_notification(self) -> None:
        audio = Mock()
        audio.AudioObjectHasProperty.return_value = False
        stderr = StringIO()
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.time, "sleep"),
            patch.object(play.shutil, "which", return_value="/usr/bin/afplay"),
            patch.object(play.macos_input, "_load_core_audio", return_value=audio),
            patch.object(play.macos_input, "_load_core_foundation"),
            patch.object(play.subprocess, "run") as run,
            redirect_stderr(stderr),
        ):
            self._set_status("done")

        self.assertEqual(
            stderr.getvalue(),
            "CoreAudioがプロセス一覧プロパティを提供していないため、"
            "通話中の入力を確認できません。"
            "通常の通知音判定を続けます。\n",
        )
        audio.AudioObjectGetPropertyDataSize.assert_not_called()
        run.assert_called_once_with(
            ["/usr/bin/afplay", str(self._sounds / "02.mp3")],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            timeout=play.PLAYBACK_TIMEOUT_SECONDS,
        )

    def test_macos_process_list_read_error_propagates(self) -> None:
        audio = Mock()
        audio.AudioObjectHasProperty.return_value = True
        audio.AudioObjectGetPropertyDataSize.return_value = 1
        stderr = StringIO()
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.time, "sleep"),
            patch.object(play.shutil, "which", return_value="/usr/bin/afplay"),
            patch.object(play.macos_input, "_load_core_audio", return_value=audio),
            patch.object(play.macos_input, "_load_core_foundation"),
            patch.object(play.subprocess, "run") as run,
            redirect_stderr(stderr),
            self.assertRaises(play.macos_input._AudioPropertyError) as error,
        ):
            self._set_status("done")

        self.assertEqual(error.exception.status, 1)
        self.assertEqual(stderr.getvalue(), "")
        run.assert_not_called()

    def test_pane_closed_during_input_check_prevents_playback(self) -> None:
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.time, "sleep") as sleep,
            patch.object(play.shutil, "which", return_value="/usr/bin/afplay"),
            patch.object(play.macos_input, "has_active_call_input") as active,
            patch.object(play.subprocess, "run") as run,
        ):

            def close_pane() -> bool:
                sleep.assert_called_once_with(play.EVENT_SETTLE_SECONDS)
                self.assertEqual(
                    self._read_state()["pane_statuses"], {"pane-1": "done"}
                )
                descriptor = os.open(self._state_dir / "state.lock", os.O_RDWR)
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    os.close(descriptor)
                self._run_event("pane.closed", {"pane_id": "pane-1"})
                return False

            active.side_effect = close_pane
            self._set_status("done")

        active.assert_called_once()
        run.assert_not_called()
        self.assertEqual(
            self._read_state(), self._initial_state | {"pane_statuses": {}}
        )

    def test_manual_play_skips_input_check(self) -> None:
        with (
            patch.object(play.sys, "platform", "darwin"),
            patch.object(play.sys, "argv", ["play.py", "manual"]),
            patch.object(play.shutil, "which", return_value="/usr/bin/afplay"),
            patch.object(
                play.macos_input, "has_active_call_input", return_value=True
            ) as active,
            patch.object(play.subprocess, "run") as run,
        ):
            play.main()

        active.assert_not_called()
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0], ["/usr/bin/afplay", str(self._sounds / "02.mp3")]
        )

    def test_wsl_checks_input_with_windows_powershell(self) -> None:
        script_path = Path(__file__).with_name("windows_input.ps1")
        script = script_path.read_text(encoding="utf-8")
        (self._plugin_root / script_path.name).write_text(script, encoding="utf-8")
        executable_paths = {
            "powershell.exe": "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
            "ffplay.exe": "/mnt/c/ffmpeg/bin/ffplay.exe",
            "wslpath": "/usr/bin/wslpath",
        }
        with (
            patch.object(play.sys, "platform", "linux"),
            patch.object(
                play.platform, "release", return_value="5.15.0-microsoft-standard-WSL2"
            ),
            patch.object(play.time, "sleep"),
            patch.object(play.shutil, "which", side_effect=executable_paths.get),
            patch.object(play.subprocess, "run") as run,
            patch.object(play, "_play_sound") as play_sound,
        ):
            run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=b"True\r\n"
            )
            self._set_status("done")
            play_sound.assert_not_called()
            run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=b"False\r\n"
            )
            self._set_status("blocked")

        self.assertEqual(run.call_count, 2)
        for invocation in run.call_args_list:
            command = invocation.args[0]
            self.assertEqual(
                command[:-1],
                [
                    executable_paths["powershell.exe"],
                    "-NoProfile",
                    "-NonInteractive",
                    "-Mta",
                    "-OutputFormat",
                    "Text",
                    "-EncodedCommand",
                ],
            )
            self.assertEqual(base64.b64decode(command[-1]).decode("utf-16-le"), script)
            self.assertTrue(invocation.kwargs["check"])
        play_sound.assert_called_once()
        self.assertEqual(play_sound.call_args.args[1], self._sounds / "02.mp3")


if __name__ == "__main__":
    unittest.main()
