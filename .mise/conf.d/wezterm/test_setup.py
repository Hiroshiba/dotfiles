import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup


class _FontDeploymentTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="hiho_wezterm_setup_test_")
        self.addCleanup(directory.cleanup)
        root = Path(directory.name) / "日本語 with spaces"
        self._source = root / "PlemolJPConsole"
        self._source.mkdir(parents=True)
        self._home = root / "home"
        self._destination = self._home / ".config" / "wezterm" / "fonts"

    def test_font_deployment_and_repeated_apply(self) -> None:
        regular = self._source / "PlemolJPConsole-Regular.ttf"
        bold = self._source / "PlemolJPConsole-Bold.ttf"
        regular.write_bytes(bytes(range(256)))
        bold.write_bytes(bytes(range(256)) * 2)
        fonts = [regular, bold]
        self.assertEqual(setup._write_fonts(fonts, self._destination), 2)
        targets = {font: self._destination / font.name for font in fonts}
        for font, target in targets.items():
            self.assertEqual(target.read_bytes(), font.read_bytes())
        timestamps = {
            font: target.stat().st_mtime_ns for font, target in targets.items()
        }
        self.assertEqual(setup._write_fonts(fonts, self._destination), 0)
        for font, target in targets.items():
            self.assertEqual(target.stat().st_mtime_ns, timestamps[font])

        regular.write_bytes(b"updated")
        self.assertEqual(setup._write_fonts(fonts, self._destination), 1)
        self.assertEqual(targets[regular].read_bytes(), b"updated")
        self.assertEqual(targets[bold].stat().st_mtime_ns, timestamps[bold])

    def test_missing_fonts(self) -> None:
        with (
            patch.object(setup, "_font_directory", return_value=self._source),
            patch.object(setup.Path, "home", return_value=self._home),
            self.assertRaises(FileNotFoundError),
        ):
            setup.main()


if __name__ == "__main__":
    unittest.main()
