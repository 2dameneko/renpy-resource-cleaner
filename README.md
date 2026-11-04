# RenPy Archive Cleaner

A lightweight tool to strip metadata from MP3 and PNG files inside RenPy game archives (ZIP and tar), reducing file size without re-encoding audio or altering image quality.

## Features

- **MP3 cleaning**: Removes ID3/APEv2 tags without re-encoding audio
- **PNG cleaning**: Strips metadata while preserving image quality
- **Archive-aware**: Processes entire archives in one command
- **ZIP**: Windows / macOS / itch.io (`market.zip`) distributions
- **TAR** (`.tar`, `.tar.gz`/`.tgz`, `.tar.bz2`): Linux distributions — members are streamed, so Unix permission bits (e.g. `+x` on the launcher `.sh`) survive even when repacking on Windows, where extract/repack would lose them

## Usage

```bash
# Basic usage (creates input_cleaned.zip / input_cleaned.tar.bz2)
python renpy-resource-cleaner.py game-archive.zip
python renpy-resource-cleaner.py game-linux-distribution.tar.bz2

# Specify custom output filename
python renpy-resource-cleaner.py input.zip output.zip

# Preview changes without modifying files
python renpy-resource-cleaner.py --dry-run game-archive.zip
```

## Requirements

```bash
pip install mutagen pillow
```

## Notes

- Only processes `.mp3` and `.png` files (other files pass through unchanged)
- Original archive remains unmodified — cleaned version is saved separately
- Safe for RenPy game archives — maintains archive structure, entry order,
  timestamps and Unix mode bits
