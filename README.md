# RenPy Archive Cleaner

A lightweight tool to strip metadata from MP3 and PNG files inside RenPy game archives (ZIP files), reducing file size without re-encoding audio or altering image quality.

## Features

- **MP3 cleaning**: Removes ID3/APEv2 tags without re-encoding audio
- **PNG cleaning**: Strips metadata while preserving image quality
- **Archive-aware**: Processes entire ZIP archives in one command

## Usage

```bash
# Basic usage (creates input_cleaned.zip)
python renpy-resource-cleaner.py game-archive.zip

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
- Original archive remains unmodified – cleaned version is saved separately
- Safe for RenPy game archives – maintains archive structure and functionality
