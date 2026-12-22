"""A typo-tolerant name lookup: a Tantivy side index of one state's party names.

    uv run python -m equity.name_index build --state NJ          # -> data/name_index/NJ/
    uv run python -m equity.name_index query "JOHN SMIHT" --state NJ [--edits 2] [--json]
    uv run python -m equity.name_index status
    uv run python -m equity.name_index bench --state NJ --n 100  # counts only, never names

The search index finds names by exact name_key, by words, by sound and by one edit in one
word (equity.search). This side index finds the names those lookups miss: a misspelled or
transposed word in every word of the name (SMIHT, JOHNOSN), a missing letter in a short word,
two edits in a long one. It is a lookup aid only. Its hits are candidates: they carry no
search rule score, are labelled `fuzzy (n edits)` wherever they are shown, and never change
an identity grade (the matcher's rules, `equity.search --grade`, decide identity).

How it works, all fixed rules (no model, no learned weights):

  * One Tantivy document per party record (source_id:party_id) of the state's `names` rows.
    The indexed words are the record's name_key words (the matcher's key: upper-case, letters
    and digits, JR/SR/AND/TR/... dropped, de-duplicated) split on spaces. No stemming, no
    stopword list, no lower-casing beyond the key's own: BANKS and WILL stay words.
  * A query is the query name's name_key. Every word is required. A word may differ from a
    name word by up to `edits` edits (a letter dropped, added, changed, or two neighbours
    swapped; default 1, at most 2), less for short words: 1-2 letters exact, 3-5 letters at
    most 1 edit, 6+ letters up to `edits`. Each query word is paired with a different name word.
  * Hits rank by the number of query words that match exactly, then total edits, then the
    number of extra name words, then name and ref.

Beside the Tantivy files (`<dir>/tantivy/`) `build.json` records the state, row count, the
search index version it was built from (a hash of the state's source versions in the search
index's `sources` table), and when it was built.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import statistics
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import tantivy

from equity.search_index import DEFAULT_DB, connect, not_restricted, restricted_sources

DEFAULT_ROOT = Path("data/name_index")
LAYOUT = 1  # bump when the document layout changes; build.json records it
MAX_EDITS = 2
FETCH = 2000  # documents read from Tantivy per query before they are ranked here
MIN_FREE_MB = 2100  # build stops, and removes what it wrote, below this much free disk
SEP = "\x1f"  # between the stored record's fields
FIELDS = ("source_id", "party_id", "raw_name", "party_kind", "address_id", "name_flag")
# Scores inside Tantivy only order the documents it hands back (best FETCH first): every
# required word adds 1, an exact word 4 more, a word within one edit (when 2 are allowed) 1.
EXACT_BONUS = 4.0
NEAR_BONUS = 1.0


@dataclass(frozen=True)
class FuzzyMatch:
    """One party record a fuzzy query found, with how far its name is from the query."""

    source_id: str
    party_id: str
    raw_name: str
    party_kind: str | None
    address_id: str | None
    name_flag: str | None
    name_key: str
    state: str
    edits: int  # total edits between the query words and the name words they paired with
    exact_words: int  # query words found unchanged in the name
    extra_words: int  # name words no query word paired with

    @property
    def ref(self) -> str:
        return f"{self.source_id}:{self.party_id}"

    @property
    def match(self) -> str:
        return f"fuzzy ({self.edits} edit{'' if self.edits == 1 else 's'})"


def word_budget(word: str, edits: int) -> int:
    """The edits a query word may have: none for 1-2 letters, at most 1 for 3-5, else edits."""
    if len(word) <= 2:
        return 0
    return min(edits, 1) if len(word) <= 5 else edits


def osa(a: str, b: str) -> int:
    """Optimal string alignment distance: insertions, deletions, substitutions and swaps of
    two neighbouring letters each cost 1 (Tantivy's fuzzy query with transposition cost 1)."""
    if a == b:
        return 0
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def pair_words(query: list[str], name: list[str], budgets: list[int]) -> tuple[int, int] | None:
    """Pair each query word with a different name word within its budget, fewest total edits
    first (then most exact words); (edits, exact_words), or None when no pairing exists."""
    dist = [[osa(q, n) for n in name] for q in query]

    @cache
    def best(i: int, used: int) -> tuple[int, int] | None:
        if i == len(query):
            return (0, 0)
        out: tuple[int, int] | None = None
        for j, d in enumerate(dist[i]):
            if used >> j & 1 or d > budgets[i]:
                continue
            rest = best(i + 1, used | 1 << j)
            if rest is not None:
                cand = (rest[0] + d, rest[1] - (d == 0))
                out = cand if out is None or cand < out else out
        return out

    found = best(0, 0)
    return None if found is None else (found[0], -found[1])


def schema() -> tantivy.Schema:
    sb = tantivy.SchemaBuilder()
    # The name_key words; stored so a hit's key comes back. "whitespace" splits on spaces
    # and changes nothing else (no lower-casing, stemming or stopwords).
    sb.add_text_field("words", stored=True, tokenizer_name="whitespace", index_option="basic")
    sb.add_bytes_field("rec", stored=True, indexed=False, fast=False)
    return sb.build()


def free_mb(path: Path) -> int:
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free // (1024 * 1024)


class DiskGuardError(RuntimeError):
    pass


def index_version(con: duckdb.DuckDBPyConnection, state: str) -> tuple[str, list[str]]:
    """A hash of the state's source versions in the search index, and those source ids."""
    rows = con.execute(
        "SELECT source_id, version FROM sources WHERE state = ? ORDER BY source_id", [state]
    ).fetchall()
    text = "\n".join(f"{s}={v}" for s, v in rows)
    return hashlib.sha256(text.encode()).hexdigest()[:16], [str(s) for s, _v in rows]


def _payload(row: Iterable[Any]) -> bytes:
    return SEP.join("" if v is None else str(v).replace(SEP, " ") for v in row).encode()


def build(
    state: str,
    db: Path = DEFAULT_DB,
    out: Path | None = None,
    min_free_mb: int = MIN_FREE_MB,
    log: Callable[[str], None] = print,
    batch: int = 50_000,
    heap_mb: int = 256,
) -> dict[str, Any]:
    """Index one state's party names from the search index (read-only) into out (default
    data/name_index/<STATE>/). Writes into a sibling `.building` folder and swaps it in only
    when complete; stops and removes it if free disk falls under min_free_mb."""
    state = state.upper()
    dest = out or DEFAULT_ROOT / state
    tmp = dest.with_name(dest.name + ".building")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "tantivy").mkdir(parents=True)
    started = time.monotonic()
    con = connect(db, read_only=True)
    try:
        con.execute("SET threads = 2")
        version, sources = index_version(con, state)
        if not sources:
            raise LookupError(f"no sources for state {state} in {db}")
        quoted = ", ".join("'" + s.replace("'", "''") + "'" for s in sources)
        cur = con.execute(
            f"SELECT n.name_key, {', '.join('n.' + f for f in FIELDS)} FROM names n "  # noqa: S608
            f"WHERE n.source_id IN ({quoted}) AND coalesce(n.name_key, '') <> '' "
            f"{not_restricted('n.source_id')}"
        )
        index = tantivy.Index(schema(), path=str(tmp / "tantivy"), reuse=False)
        writer = index.writer(heap_size=heap_mb * 1024 * 1024, num_threads=1)
        rows = 0
        while chunk := cur.fetchmany(batch):
            for r in chunk:
                writer.add_document(tantivy.Document(words=[str(r[0])], rec=[_payload(r[1:])]))
            rows += len(chunk)
            if free_mb(tmp) < min_free_mb:
                raise DiskGuardError(f"free disk under {min_free_mb} MB after {rows:,} rows")
            log(f"{state}: {rows:,} names, {_size_mb(tmp):.0f} MB, {free_mb(tmp):,} MB free")
        writer.commit()
        writer.wait_merging_threads()
        if free_mb(tmp) < min_free_mb:
            raise DiskGuardError(f"free disk under {min_free_mb} MB after the final commit")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        con.close()
    meta = {
        "state": state,
        "rows": rows,
        "index_version": version,
        "sources": len(sources),
        "layout": LAYOUT,
        "tantivy": tantivy.__version__ if hasattr(tantivy, "__version__") else None,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "build_seconds": round(time.monotonic() - started, 1),
        "size_mb": round(_size_mb(tmp), 1),
    }
    (tmp / "build.json").write_text(json.dumps(meta, indent=2) + "\n")
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    return meta


def _size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024 * 1024)


class NameIndex:
    """One built side index, opened read-only."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.meta: dict[str, Any] = json.loads((path / "build.json").read_text())
        self.state = str(self.meta["state"])
        self.index = tantivy.Index.open(str(path / "tantivy"))
        self.schema = self.index.schema
        self.searcher = self.index.searcher()

    def _query(self, words: list[str], budgets: list[int]) -> tantivy.Query:
        s, field = self.schema, "words"
        parts: list[tuple[tantivy.Occur, tantivy.Query]] = []
        for w, b in zip(words, budgets, strict=True):
            exact = tantivy.Query.term_query(s, field, w)
            need = exact if b == 0 else tantivy.Query.fuzzy_term_query(s, field, w, distance=b)
            parts.append((tantivy.Occur.Must, tantivy.Query.const_score_query(need, 1.0)))
            if b > 0:
                bonus = tantivy.Query.const_score_query(exact, EXACT_BONUS)
                parts.append((tantivy.Occur.Should, bonus))
            if b > 1:
                near = tantivy.Query.fuzzy_term_query(s, field, w, distance=1)
                bonus = tantivy.Query.const_score_query(near, NEAR_BONUS)
                parts.append((tantivy.Occur.Should, bonus))
        return tantivy.Query.boolean_query(parts)

    def query(self, key: str, edits: int = 1, limit: int = 25) -> tuple[list[FuzzyMatch], int]:
        """Party records whose name holds every word of key (a name_key) within the edit
        budget, best first, and how many records matched in all (before the FETCH cap)."""
        if not 0 <= edits <= MAX_EDITS:
            raise ValueError(f"edits must be 0 to {MAX_EDITS}")
        words = [w for w in key.split(" ") if w]
        if not words or len(words) > 16:
            return [], 0
        budgets = [word_budget(w, edits) for w in words]
        found = self.searcher.search(self._query(words, budgets), limit=FETCH, count=True)
        out: list[FuzzyMatch] = []
        for _score, addr in found.hits:
            doc = self.searcher.doc(addr)
            name_key = str(doc.get_first("words"))
            raw = doc.get_first("rec")
            rec = bytes(raw).decode().split(SEP) if raw is not None else []
            if len(rec) != len(FIELDS):
                continue
            name = name_key.split(" ")
            paired = pair_words(words, name, budgets)
            if paired is None:
                continue
            f = dict(zip(FIELDS, rec, strict=True))
            out.append(FuzzyMatch(
                f["source_id"], f["party_id"], f["raw_name"], f["party_kind"] or None,
                f["address_id"] or None, f["name_flag"] or None, name_key, self.state,
                paired[0], paired[1], len(name) - len(words)))  # fmt: skip
        out.sort(key=lambda m: (-m.exact_words, m.edits, m.extra_words, m.raw_name, m.ref))
        total = getattr(found, "count", None)  # set with count=True; not in the type stub
        return out[:limit], int(total or 0)


def index_dirs(state: str | None = None, root: Path = DEFAULT_ROOT) -> list[Path]:
    """Built side indexes: the state's, or every state's when state is None."""
    if state:
        d = root / state.upper()
        return [d] if (d / "build.json").exists() else []
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if (d / "build.json").exists())


def name_key(name: str, con: duckdb.DuckDBPyConnection | None = None) -> str:
    """The query's name_key, by the search index's own macro (an in-memory one if no con)."""
    c = con or connect(":memory:")
    row = c.execute("SELECT name_key(?)", [name]).fetchone()
    return str(row[0]) if row and row[0] else ""


def lookup(
    name: str,
    state: str | None = None,
    edits: int = 1,
    limit: int = 25,
    root: Path = DEFAULT_ROOT,
    con: duckdb.DuckDBPyConnection | None = None,
) -> list[FuzzyMatch]:
    """Fuzzy matches for a printed name across the built side indexes (one state, or all),
    restricted sources left out, best first."""
    key = name_key(name, con)
    hidden = restricted_sources()
    out: list[FuzzyMatch] = []
    for d in index_dirs(state, root):
        ms, _total = NameIndex(d).query(key, edits, limit + 50)
        out += [m for m in ms if m.source_id not in hidden]
    out.sort(key=lambda m: (-m.exact_words, m.edits, m.extra_words, m.raw_name, m.ref))
    return out[:limit]


def typo(word: str, rng: random.Random) -> str:
    """One edit of word: a letter dropped, added, changed, or two neighbours swapped."""
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    i = rng.randrange(len(word))
    kind = rng.choice(("drop", "add", "change", "swap"))
    if kind == "drop":
        return word[:i] + word[i + 1 :]
    if kind == "add":
        return word[:i] + rng.choice(letters) + word[i:]
    if kind == "swap" and i < len(word) - 1 and word[i] != word[i + 1]:
        return word[:i] + word[i + 1] + word[i] + word[i + 2 :]
    return word[:i] + rng.choice(letters.replace(word[i], "")) + word[i + 1 :]


def bench(path: Path, n: int = 100, edits: int = 1, limit: int = 25, seed: int = 7,
          all_words: bool = False) -> dict[str, Any]:  # fmt: skip
    """Recall and latency on n synthetic typos made from names in the index: one word (every
    word with all_words) of 4+ letters gets one edit; a query counts as found when a record
    with the original name_key is among the first `limit` hits. Counts only, never names."""
    ix = NameIndex(path)
    rng = random.Random(seed)  # noqa: S311 - reproducible synthetic typos, not secrets
    every = ix.searcher.search(tantivy.Query.all_query(), limit=ix.searcher.num_docs, count=False)
    addrs = [a for _s, a in every.hits]
    rng.shuffle(addrs)
    found = tried = 0
    times: list[float] = []
    for addr in addrs:
        if tried >= n:
            break
        key = str(ix.searcher.doc(addr).get_first("words"))
        words = key.split(" ")
        long = [i for i, w in enumerate(words) if len(w) >= 4 and w.isalpha()]
        if len(words) < 2 or not long:
            continue
        picks = long if all_words else [rng.choice(long)]
        bad = list(words)
        for i in picks:
            bad[i] = typo(words[i], rng)
        if " ".join(sorted(set(bad))) == key:
            continue
        tried += 1
        t = time.perf_counter()
        ms, _total = ix.query(" ".join(sorted(set(bad))), edits, limit)
        times.append(time.perf_counter() - t)
        found += any(m.name_key == key for m in ms)
    times.sort()
    pct = (lambda q: round(1000 * times[min(len(times) - 1, int(q * len(times)))], 1)) if times \
        else (lambda _q: None)  # fmt: skip
    return {"state": ix.state, "queries": tried, "found": found,
            "recall": round(found / tried, 3) if tried else None, "edits": edits,
            "limit": limit, "typo_in_every_word": all_words,
            "p50_ms": pct(0.50), "p95_ms": pct(0.95),
            "mean_ms": round(1000 * statistics.fmean(times), 1) if times else None}  # fmt: skip


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.name_index", description=__doc__.split("\n\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="index one state's names from the search index")
    b.add_argument("--state", required=True)
    b.add_argument("--db", type=Path, default=DEFAULT_DB)
    b.add_argument("--out", type=Path, help="default data/name_index/<STATE>")
    b.add_argument("--min-free-mb", type=int, default=MIN_FREE_MB)
    q = sub.add_parser("query", help="fuzzy name lookup (candidates, not matches)")
    q.add_argument("name")
    q.add_argument("--state")
    q.add_argument("--edits", type=int, default=1, choices=range(MAX_EDITS + 1))
    q.add_argument("--limit", type=int, default=25)
    q.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    q.add_argument("--json", action="store_true")
    st = sub.add_parser("status", help="built side indexes")
    st.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    be = sub.add_parser("bench", help="recall and latency on synthetic typos (counts only)")
    be.add_argument("--state", required=True)
    be.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    be.add_argument("--n", type=int, default=100)
    be.add_argument("--edits", type=int, default=1, choices=range(MAX_EDITS + 1))
    be.add_argument("--limit", type=int, default=25)
    be.add_argument("--all-words", action="store_true", help="a typo in every 4+ letter word")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        meta = build(args.state, args.db, args.out, args.min_free_mb,
                     log=lambda m: print(m, file=sys.stderr))  # fmt: skip
        print(json.dumps(meta, indent=2))
    elif args.cmd == "status":
        print(json.dumps([json.loads((d / "build.json").read_text())
                          for d in index_dirs(None, args.root)], indent=2))  # fmt: skip
    elif args.cmd == "bench":
        dirs = index_dirs(args.state, args.root)
        if not dirs:
            print(f"no side index for {args.state.upper()} under {args.root}", file=sys.stderr)
            return 1
        print(json.dumps(bench(dirs[0], args.n, args.edits, args.limit,
                               all_words=args.all_words), indent=2))  # fmt: skip
    else:
        if not index_dirs(args.state, args.root):
            print(f"no side index for {args.state or 'any state'} under {args.root} "
                  "(build: uv run python -m equity.name_index build --state XX)",
                  file=sys.stderr)  # fmt: skip
            return 1
        ms = lookup(args.name, args.state, args.edits, args.limit, args.root)
        if args.json:
            print(json.dumps([asdict(m) | {"ref": m.ref, "match": m.match} for m in ms],
                             indent=2))  # fmt: skip
        else:
            for m in ms:
                print(f"{m.match:16} {m.raw_name}  [{m.state}]  -> --show {m.ref}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
