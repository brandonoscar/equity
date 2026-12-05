# Report site (Evidence.dev)

A local browser view of the search index: leads per state and grade, sources per state, and
the 200 best A/B leads per state ranked by what is recoverable (the smaller of the open debt
and the equity behind it), with filters. Built with [Evidence](https://evidence.dev)
(MIT): SQL files in `sources/equity/`, pages in `pages/`.

    cd reports/evidence
    npm install          # Node 18+; package.json pins exact versions
    npm run sources      # runs the SQL against ../../data/search_index.duckdb
    npm run dev          # http://localhost:3000
    npm run build        # static site in build/

The pages name real people. Query results (`.evidence/`) and the built site (`build/`) are
git-ignored; keep them on your machine and do not publish the site. Restricted debt kinds
are left out in SQL; for anything that leaves your machine use the exports that apply the
suppression lists (`equity.facts --out`, `equity.ftm`).

Notes on the pins: `@duckdb/node-api` is overridden to 1.5.6 (Evidence's connector ships
1.4, which cannot open the index's storage format), `@babel/types` to 7.29.15 (7.29.17
depends on a helper version that was never published), and Evidence's peer dependencies
are listed explicitly because `.npmrc` sets `legacy-peer-deps` as Evidence's template does.
