# LNPG browser demo

[Open the demo](https://domel.github.io/lnpg/) and choose Turtle 1.2 or YARS-PG Core. For either format, the demo imports a Wikidata graph into DuckDB, exports it and reimports it into a fresh database. It checks the SQL results at both stages against four reference rows.

You can inspect the input, the SQL query and the YARS-LNPG graph reconstructed from DuckDB. The downloaded file uses the selected input format.

## Run locally

Use Node.js 20 or later and Python 3. Run these commands from the full repository checkout:

```sh
npm ci --prefix web
npm run build --prefix web
npm run preview --prefix web
```

Open [localhost:8000](http://127.0.0.1:8000/). The build reads the graph model and fixtures from [`cli/`](../cli/). It verifies the checksums of the Lark wheel and the DuckDB JSON extensions it downloads.

Pyodide runs the shared LNPG model and YARS-PG parser. Oxigraph handles Turtle 1.2 and DuckDB-Wasm runs the queries. These components and the inputs are served from the same site. The graph processing runs in the browser, with a fresh in-memory database for each import.

## Verify

```sh
npm exec --prefix web -- playwright install chromium
npm test --prefix web
```

To use a system Chromium, set `LNPG_CHROMIUM` to its executable path. The tests exercise both formats, check that queries return all four reference rows and cover nested RDF terms, reifiers and literal spelling.

## Deploy

The [Pages workflow](../.github/workflows/pages.yml) builds the site on pushes to `main` and publishes `web/dist/` using GitHub Actions. The same directory can be served by a static host that serves `.wasm` files as `application/wasm`. Third-party license files are included in the build.
