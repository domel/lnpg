# LNPG Python CLI

The `lnpg` command imports a graph into DuckDB so you can query it with SQL and export it again. It supports Turtle 1.2, directed YARS-PG Core and YARS-LNPG. The filename extension selects the format.

## Install and run

Use Python 3.10 or later. From the repository root, enter `cli/`. If you extracted the CLI source distribution, start in the directory containing `pyproject.toml`.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install .

work_dir=$(mktemp -d)
lnpg validate examples/mixed.yarslnpg
lnpg import examples/mixed.yarslnpg --database "$work_dir/mixed.duckdb"
lnpg query "$work_dir/mixed.duckdb" --file benchmarks/queries/q02_incidence.sql
lnpg export "$work_dir/mixed.duckdb" --output "$work_dir/restored.yarslnpg"
```

The query counts edges by their source and target types. The import command publishes a database at a new path on a filesystem that supports hard links. The query command opens the database read-only.

On Windows, activate the environment with `.venv\Scripts\activate` and use a fresh directory in place of `$work_dir`.

## Graph formats

- **Turtle 1.2** preserves RDF triple terms, reifiers, assertion membership and literal lexical forms. The importer uses the input file's IRI as the default base. The exporter emits a `VERSION "1.2"` directive and requires a graph compatible with the RDF profile. Use `lnpg rdf-import` and `lnpg rdf-export` to convert between Turtle and YARS-LNPG without a database. [Turtle 1.2 draft](https://www.w3.org/TR/2026/WD-rdf12-turtle-20261111/)
- **Directed YARS-PG Core** supports labels, properties, parallel edges, quoted primitive values, lists, structs and brace collections. The importer assigns IDs to anonymous edges. Export requires Core-compatible IDs and values, with asserted edges between nodes. [YARS-PG specification](https://doi.org/10.1109/ACCESS.2024.3403924)
- **YARS-LNPG** gives each edge an explicit ID in a namespace separate from node IDs. An endpoint of the form `(&e1)` refers to edge `e1`. A leading `~` marks an unasserted edge. Property values use JSON, and validation checks that references between edges are acyclic. [Example graph](examples/mixed.yarslnpg)

## Tests

Install the test dependencies and invoke pytest from this directory.

```sh
python -m pip install '.[test]'
python -m pytest -q
```

## Reproduce the evaluation

The reference environment used Linux and CPython 3.14.7. From this directory, use Python 3.14 and the pinned dependencies to reproduce the evaluation. Each run needs a new output directory.

```sh
python -m pip install -r requirements-reproduction.txt .
python benchmarks/reproduce.py results/quick --quick
python benchmarks/reproduce.py results/full
```

The quick run checks the tests, synthetic graphs, exchange fixtures, Wikidata projections and paired storage layouts. The full run covers 65 synthetic and exchange observations and 40 paired layout runs. Both produce CSV files and LaTeX table rows. See the [archived measurements](benchmarks/results/).

To run the Wikidata case and the paired layout experiment separately:

```sh
python benchmarks/wikidata/run.py results/tenures
python benchmarks/compare_layouts.py results/layout-comparison
```

The Wikidata case compares the SQL output with [four reference rows](benchmarks/wikidata/expected.csv) before export and after reimport. The [snapshot](benchmarks/wikidata/snapshot.json) records the entity revisions used. The layout experiment checks graph reconstruction and query answers for both DuckDB storage layouts.

To regenerate table rows from the archived measurements:

```sh
python benchmarks/tables.py benchmarks/results/duckdb.csv
python benchmarks/layout_tables.py benchmarks/results/layouts.csv
```
