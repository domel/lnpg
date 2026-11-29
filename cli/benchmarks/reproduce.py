"""Run the tests and benchmarks for the paper in a fresh output directory."""

import argparse
from pathlib import Path
import subprocess
import sys

from tables import render_tables
from layout_tables import render_layout_rows, summarize, write_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new directory for CSV, metadata and LaTeX rows')
    parser.add_argument('--quick', action='store_true', help='one repetition per depth with 1,000 edges')
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        output.mkdir(parents=True)
    except OSError as error:
        parser.error(str(error))

    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, '-m', 'pytest', '-q', '-o', 'pythonpath='], cwd=root, check=True)

    repeats = '1' if args.quick else '5'
    edges = ['1000'] if args.quick else ['1000', '10000', '100000']
    benchmark = [sys.executable, 'benchmarks/run.py', '--repeats', repeats, '--threads', '1']
    synthetic = output / 'duckdb.csv'
    subprocess.run(
        [*benchmark, '--edges', *edges, '--depths', '0', '2', '5', '--seed', '42',
         '--nested-ratio', '0.3', '--unasserted-ratio', '0.2', '--output', str(synthetic)],
        cwd=root, check=True,
    )
    subprocess.run(
        [*benchmark, '--fixtures-only', '--rdf-input', 'examples/rdf12.ttl',
         '--pg-input', 'examples/property.yarspg', '--output', str(output / 'formats.csv')],
        cwd=root, check=True,
    )
    subprocess.run(
        [sys.executable, 'benchmarks/wikidata/run.py', str(output / 'wikidata'), '--repeats', repeats],
        cwd=root, check=True,
    )
    layout_output = output / 'layouts'
    layout_benchmark = [sys.executable, 'benchmarks/compare_layouts.py', str(layout_output)]
    if args.quick:
        layout_benchmark.append('--quick')
    subprocess.run(layout_benchmark, cwd=root, check=True)
    layout_summary = summarize(layout_output / 'layouts.csv')
    with (layout_output / 'layouts-summary.csv').open('w', newline='', encoding='utf8') as stream:
        write_summary(layout_summary, stream)
    (layout_output / 'layout-table.tex').write_text(render_layout_rows(layout_summary), encoding='utf8')
    (output / 'benchmark-tables.tex').write_text(render_tables(synthetic), encoding='utf8')
    print(f'Results written to {output}')


if __name__ == '__main__':
    main()
