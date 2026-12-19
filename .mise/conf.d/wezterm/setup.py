import os
import subprocess
from pathlib import Path


def main() -> None:
    """WezTerm用のフォントを配置する。"""
    source = _font_directory()
    destination = Path.home() / ".config" / "wezterm" / "fonts"
    fonts = sorted(source.glob("*.ttf"))
    if len(fonts) == 0:
        raise FileNotFoundError(f"配置するフォントがありません: {source}")

    changed = _write_fonts(fonts, destination)
    print(f"フォント{len(fonts)}個を確認し、{changed}個を配置しました")


def _font_directory() -> Path:
    result = subprocess.run(
        ["mise", "where", "github:yuru7/PlemolJP"],
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    return Path(result.stdout.strip()) / "PlemolJPConsole"


def _write_fonts(fonts: list[Path], destination: Path) -> int:
    destination.mkdir(parents=True, exist_ok=True)
    changed = 0
    for font in fonts:
        target = destination / font.name
        contents = font.read_bytes()
        if target.is_file() and target.read_bytes() == contents:
            continue
        temporary_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary_path.write_bytes(contents)
        temporary_path.replace(target)
        changed += 1
    return changed


if __name__ == "__main__":
    main()
