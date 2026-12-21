"""Prepare verified CN report excerpts for zero-model and published report readers."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_data.disclosure_notes import prepare_notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', type=Path, required=True)
    parser.add_argument('--cache-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--sha256')
    args = parser.parse_args()
    if bool(args.pdf) != bool(args.sha256):
        parser.error('supply both --pdf and --sha256 for a pinned replay')
    result = asyncio.run(prepare_notes(args.analysis.read_bytes(), args.output_dir, args.cache_dir,
                                       local_pdf=args.pdf, expected_pdf_hash=args.sha256))
    print(result['code'], result['period'], [(item['topic'], item['page']) for item in result['items']])


if __name__ == '__main__':
    main()
