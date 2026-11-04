#!/usr/bin/env python3
"""
RenPy Game Archive Cleaner
Cleans MP3 and PNG files in a RenPy game archive by stripping metadata.
Supports ZIP (Windows/macOS/itch packages) and tar archives
(.tar/.tar.gz/.tgz/.tar.bz2, Linux packages).
Usage: python renpy_cleaner.py input.zip [output.zip]
"""

import os
import sys
import argparse
import io
import tarfile
import tempfile
import zipfile
import shutil
from pathlib import Path
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, ID3NoHeaderError
from mutagen.apev2 import APEv2, APENoHeaderError
from PIL import Image
from PIL.PngImagePlugin import PngInfo


class MP3Cleaner:
    """Clean MP3 files by removing metadata without re-encoding."""
    
    @staticmethod
    def clean(file_path):
        """
        Clean an MP3 file by removing all metadata/tags without re-encoding.
        
        Args:
            file_path (Path): Path to the MP3 file to clean
        
        Returns:
            bool: True if successful, False if failed
        """
        try:
            # Load the MP3 file
            audio = MP3(file_path)
            
            # Remove ID3 tags (both v1 and v2)
            if audio.tags is not None:
                audio.delete()
            
            # Also try to remove APEv2 tags if present
            try:
                ape = APEv2(file_path)
                ape.clear()
                ape.save()
            except APENoHeaderError:
                # No APEv2 tags present, that's fine
                pass
            except Exception as e:
                print(f"Warning: Could not remove APEv2 tags: {e}")
            
            # Save the cleaned file (this doesn't re-encode the audio data)
            audio.save()

            # mutagen's delete() leaves an empty ID3v2 header stub (and may
            # keep an ID3v1 trailer); drop those leftovers byte-wise so the
            # file starts directly with MPEG audio frames.
            MP3Cleaner._strip_id3_headers(Path(file_path))

            # Verify the file was saved correctly
            if not file_path.exists():
                print(f"Error: Failed to save cleaned file: {file_path}")
                return False
            
            return True
            
        except Exception as e:
            print(f"Error processing {file_path}: {e}")
            return False

    @staticmethod
    def _strip_id3_headers(file_path):
        """
        Remove leading ID3v2 headers and trailing ID3v1 tags at the byte
        level. An ID3v2 header is stripped only when it carries no frames:
        everything between the fixed 10-byte header and the first MPEG
        frame sync is zero padding (this is what mutagen's delete() leaves
        behind; note its size field may not match the padding actually
        written, so the declared size is not trusted). Frame IDs are ASCII
        and never collide with the 0xFFE* sync, making the check safe.

        Args:
            file_path (Path): Path to the MP3 file to rewrite
        """
        try:
            data = file_path.read_bytes()
            start = 0
            while data[start:start + 3] == b"ID3":
                j = k = start + 10
                while k < len(data) and data[k] == 0:
                    k += 1
                if k == j or k >= len(data):  # no padding or truncated
                    break
                if not (data[k] == 0xFF and k + 1 < len(data)
                        and data[k + 1] & 0xE0 == 0xE0):
                    break
                start = k
            end = len(data)
            if end - start > 128 and data[end - 128:end - 125] == b"TAG":
                end -= 128
            if start == 0 and end == len(data):
                return
            file_path.write_bytes(data[start:end])
        except Exception as e:
            print(f"Warning: could not strip ID3 headers from {file_path}: {e}")


class PNGCleaner:
    """Clean PNG files by stripping metadata while preserving image properties."""
    
    @staticmethod
    def clean(file_path):
        """
        Clean a PNG file by stripping all metadata and resaving with original properties.
        
        Args:
            file_path (Path): Path to the PNG file to clean
        
        Returns:
            bool: True if successful, False if failed
        """
        try:
            # Open the image
            with Image.open(file_path) as img:
                # Get original properties
                original_mode = img.mode
                original_size = img.size
                original_format = img.format
                
                # Create a new image with the same properties
                cleaned_img = img.copy()
                
                # Prepare to save without metadata
                png_info = PngInfo()
                
                # Save the cleaned image
                cleaned_img.save(file_path, format='PNG', pnginfo=png_info, optimize=True)
                
                # Verify the file was saved correctly
                if not file_path.exists():
                    print(f"Error: Failed to save cleaned file: {file_path}")
                    return False
                
                return True
                
        except Exception as e:
            print(f"Error processing {file_path}: {e}")
            return False


class RenPyArchiveCleaner:
    """Main class to handle ZIP archive processing."""
    
    def __init__(self, input_zip, output_zip=None, dry_run=False):
        self.input_zip = Path(input_zip)
        if output_zip:
            self.output_zip = Path(output_zip)
        else:
            # Generate output filename if not provided
            stem = self.input_zip.stem
            suffix = self.input_zip.suffix
            self.output_zip = self.input_zip.with_name(f"{stem}_cleaned{suffix}")
        
        self.dry_run = dry_run
        self.temp_dir = None
        # Original ZipInfo entries (filename -> ZipInfo) from the input
        # archive, used to restore Unix permission bits on repack.
        self.original_entries = {}
        self.stats = {
            'mp3_total': 0,
            'mp3_success': 0,
            'mp3_failed': 0,
            'png_total': 0,
            'png_success': 0,
            'png_failed': 0
        }
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        # Clean up temporary directory if it exists
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)
    
    def extract_archive(self):
        """Extract the input ZIP file to a temporary directory."""
        if not self.input_zip.exists():
            raise FileNotFoundError(f"Input file not found: {self.input_zip}")
        
        # Create temporary directory
        self.temp_dir = tempfile.mkdtemp(prefix="renpy_clean_")
        print(f"Extracting archive to: {self.temp_dir}")
        
        # Extract ZIP file, remembering original entry metadata
        with zipfile.ZipFile(self.input_zip, 'r') as zip_ref:
            self.original_entries = {i.filename: i for i in zip_ref.infolist()}
            zip_ref.extractall(self.temp_dir)
        
        return Path(self.temp_dir)
    
    def clean_directory(self, directory):
        """Recursively clean MP3 and PNG files in the directory."""
        directory = Path(directory)
        
        print(f"Scanning directory: {directory}")
        
        # Clean MP3 files
        print("\n" + "="*50)
        print("Cleaning MP3 files...")
        print("="*50)
        
        for mp3_file in directory.rglob('*.mp3'):
            self.stats['mp3_total'] += 1
            
            if self.dry_run:
                print(f"[DRY RUN] Would clean MP3: {mp3_file.relative_to(directory)}")
                self.stats['mp3_success'] += 1
                continue
            
            print(f"Processing MP3: {mp3_file.relative_to(directory)}")
            
            if MP3Cleaner.clean(mp3_file):
                self.stats['mp3_success'] += 1
                print(f"Successfully cleaned")
            else:
                self.stats['mp3_failed'] += 1
                print(f"Failed to clean")
        
        # Clean PNG files
        print("\n" + "="*50)
        print("Cleaning PNG files...")
        print("="*50)
        
        for png_file in directory.rglob('*.png'):
            self.stats['png_total'] += 1
            
            if self.dry_run:
                print(f"[DRY RUN] Would clean PNG: {png_file.relative_to(directory)}")
                self.stats['png_success'] += 1
                continue
            
            print(f"Processing PNG: {png_file.relative_to(directory)}")
            
            if PNGCleaner.clean(png_file):
                self.stats['png_success'] += 1
                print(f"Successfully cleaned")
            else:
                self.stats['png_failed'] += 1
                print(f"Failed to clean")
    
    def create_archive(self, directory):
        """Create a new ZIP archive from the cleaned directory."""
        if self.dry_run:
            print(f"[DRY RUN] Would create output archive: {self.output_zip}")
            return
        
        print(f"\nCreating output archive: {self.output_zip}")
        
        # Create ZIP file. Entries that existed in the input archive are
        # rewritten through their original ZipInfo so Unix permission bits
        # (external_attr) and timestamps survive; plain zipfile.write()
        # drops the mode bits, which breaks macOS bundles (+x launcher).
        with zipfile.ZipFile(self.output_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, dirs, files in os.walk(directory):
                for file in files:
                    file_path = os.path.join(root, file)
                    # Store with relative path
                    arcname = os.path.relpath(file_path, directory)
                    arcname = arcname.replace(os.sep, '/')
                    orig = self.original_entries.get(arcname)
                    if orig is None:
                        zipf.write(file_path, arcname)
                        continue
                    info = zipfile.ZipInfo(arcname, date_time=orig.date_time)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.create_system = orig.create_system
                    info.external_attr = orig.external_attr
                    with open(file_path, 'rb') as src, zipf.open(info, 'w') as dst:
                        shutil.copyfileobj(src, dst)
        
        print(f"Archive created successfully: {self.output_zip}")
    
    def print_summary(self):
        """Print processing summary."""
        print("\n" + "="*50)
        print("PROCESSING SUMMARY")
        print("="*50)
        
        print(f"\nMP3 Files:")
        print(f"  Total found: {self.stats['mp3_total']}")
        print(f"  Successfully cleaned: {self.stats['mp3_success']}")
        print(f"  Failed: {self.stats['mp3_failed']}")
        
        print(f"\nPNG Files:")
        print(f"  Total found: {self.stats['png_total']}")
        print(f"  Successfully cleaned: {self.stats['png_success']}")
        print(f"  Failed: {self.stats['png_failed']}")
        
        total_files = self.stats['mp3_total'] + self.stats['png_total']
        total_success = self.stats['mp3_success'] + self.stats['png_success']
        total_failed = self.stats['mp3_failed'] + self.stats['png_failed']
        
        print(f"\nTOTAL:")
        print(f"  All files: {total_files}")
        print(f"  Successfully cleaned: {total_success}")
        print(f"  Failed: {total_failed}")
        
        if total_failed > 0:
            print(f"\n⚠️  Warning: {total_failed} files failed to process.")
            return False
        else:
            print(f"\nAll files have been successfully cleaned!")
            return True
    
    def run(self):
        """Main processing pipeline."""
        print(f"RenPy Archive Cleaner")
        print(f"{'='*50}")
        print(f"Input archive: {self.input_zip}")
        print(f"Output archive: {self.output_zip}")
        
        if self.dry_run:
            print(f"\nDRY RUN MODE - No files will be modified")
        
        try:
            # Extract archive
            temp_dir = self.extract_archive()
            
            # Clean files in the extracted directory
            self.clean_directory(temp_dir)
            
            # Create new archive
            if not self.dry_run:
                self.create_archive(temp_dir)
            
            # Print summary
            success = self.print_summary()
            
            if self.dry_run:
                print(f"\nDry run completed. Review the changes above.")
                print(f"   Run without --dry-run to actually clean the files.")
            
            return success
            
        except Exception as e:
            print(f"\nError during processing: {e}", file=sys.stderr)
            return False


class TarArchiveCleaner(RenPyArchiveCleaner):
    """Tar variant (.tar/.tar.gz/.tgz/.tar.bz2, used by Linux distributions).

    Members are streamed instead of extracted to the filesystem, and every
    tar header (mode, uid/gid, mtime, uname) is carried over untouched, so
    Unix permission bits - notably the +x on launcher .sh files - survive
    even when the tool runs on Windows, where extract/repack would lose
    them (see RenPy's own warning about repacking Linux dists on Windows).
    """

    COMPRESSION = {'.tar': '', '.tar.gz': 'gz', '.tgz': 'gz', '.tar.bz2': 'bz2'}

    @classmethod
    def is_tar(cls, name):
        name = str(name).lower()
        return any(name.endswith(sfx) for sfx in cls.COMPRESSION)

    def __init__(self, input_tar, output_tar=None, dry_run=False):
        super().__init__(input_tar, output_tar, dry_run)
        if not output_tar:
            # Path.stem would only strip ".bz2" from ".tar.bz2"; derive the
            # full archive suffix instead.
            name = self.input_zip.name.lower()
            sfx = next((s for s in self.COMPRESSION if name.endswith(s)), '.tar')
            stem = self.input_zip.name[:-len(sfx)]
            self.output_zip = self.input_zip.with_name(f"{stem}_cleaned{sfx}")

    def run(self):
        print(f"RenPy Archive Cleaner (tar)")
        print(f"{'='*50}")
        print(f"Input archive: {self.input_zip}")
        print(f"Output archive: {self.output_zip}")
        if self.dry_run:
            print(f"\nDRY RUN MODE - No files will be modified")

        try:
            if not self.input_zip.exists():
                raise FileNotFoundError(f"Input file not found: {self.input_zip}")
            name = self.input_zip.name.lower()
            comp = next((c for sfx, c in self.COMPRESSION.items() if name.endswith(sfx)), '')
            out_mode = f"w:{comp}" if comp else "w"

            with tarfile.open(self.input_zip, "r:*") as tin:
                if self.dry_run:
                    for ti in tin:
                        kind = self._cleanable(ti)
                        if kind:
                            self.stats[kind + '_total'] += 1
                            self.stats[kind + '_success'] += 1
                            print(f"[DRY RUN] Would clean {kind.upper()}: {ti.name}")
                    return self.print_summary()

                with tarfile.open(self.output_zip, out_mode) as tout:
                    for ti in tin:
                        kind = self._cleanable(ti)
                        if not kind:
                            tout.addfile(ti, tin.extractfile(ti) if ti.isfile() else None)
                            continue
                        self.stats[kind + '_total'] += 1
                        print(f"Processing {kind.upper()}: {ti.name}")
                        data = tin.extractfile(ti).read()
                        with tempfile.TemporaryDirectory() as td:
                            path = Path(td) / (Path(ti.name).name or "file")
                            path.write_bytes(data)
                            cleaner = MP3Cleaner if kind == 'mp3' else PNGCleaner
                            if cleaner.clean(path):
                                data = path.read_bytes()
                                self.stats[kind + '_success'] += 1
                            else:
                                self.stats[kind + '_failed'] += 1
                                print("Failed to clean")
                        ti.size = len(data)
                        tout.addfile(ti, io.BytesIO(data))

            print(f"\nArchive created successfully: {self.output_zip}")
            return self.print_summary()

        except Exception as e:
            print(f"\nError during processing: {e}", file=sys.stderr)
            return False

    @staticmethod
    def _cleanable(ti):
        if not ti.isfile():
            return None
        low = ti.name.lower()
        if low.endswith('.mp3'):
            return 'mp3'
        if low.endswith('.png'):
            return 'png'
        return None


def main():
    """Main function to handle command line arguments."""
    parser = argparse.ArgumentParser(
        description='Clean MP3 and PNG files in a RenPy game archive by stripping metadata.'
    )
    parser.add_argument('input', help='Input archive file (.zip, .tar, .tar.gz/.tgz, .tar.bz2)')
    parser.add_argument('output', nargs='?', help='Output archive file (optional)')
    parser.add_argument('--dry-run', action='store_true', 
                       help='Show what would be cleaned without making changes')
    
    args = parser.parse_args()
    
    # Create cleaner instance and run (tar support: Linux distributions)
    cls = TarArchiveCleaner if TarArchiveCleaner.is_tar(args.input) else RenPyArchiveCleaner
    with cls(args.input, args.output, args.dry_run) as cleaner:
        success = cleaner.run()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()