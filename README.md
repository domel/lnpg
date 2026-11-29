# LNPG Toolkit

The LNPG toolkit uses labeled nested property graphs as a common representation for RDF 1.2 graphs and directed property graphs. An LNPG edge can refer to another edge as an endpoint, and each edge records whether it is asserted. This lets the toolkit preserve parallel property graph edges and distinguish asserted RDF triples from triples used only as terms.

- [Python CLI](cli/README.md) imports Turtle 1.2, directed YARS-PG Core and YARS-LNPG into DuckDB, runs SQL and exports graphs. Its directory also contains the tests, inputs, queries and measurements used in the evaluation.
- [Browser demo](https://domel.github.io/lnpg/) runs the Wikidata example in Turtle 1.2 and YARS-PG Core. It displays the source graph, its YARS-LNPG representation and the exported graph. The [web README](web/README.md) explains how to run the demo locally.

## Reproduce the evaluation

Start with the [quick reproduction run](cli/README.md#reproduce-the-evaluation). It checks the query results and graph round trips before writing the benchmark tables.

## License and citation

The code, grammars, scripts and original examples are available under the [MIT License](LICENSE). The bundled Wikidata snapshot and its projections use [CC0 1.0](https://www.wikidata.org/wiki/Wikidata:Licensing).

Cite the version you used. LNPG Toolkit is archived on Zenodo from GitHub tag `v0.1.1` under DOI [`10.5281/zenodo.24660011`](https://doi.org/10.5281/zenodo.24660011). See [citation metadata](CITATION.cff) for the author and version.
