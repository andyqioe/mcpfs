# Semantic tool search prototype

The mounted `search --semantic` command accepts a natural-language request and returns up to three tool paths by default. Run a candidate with `--help` to inspect its advertised schema. Searching sends no tool calls to the mounted servers. The fixture in this directory publishes real MCP descriptions and implements each tool call locally as a mock. [Description sources](SOURCES.md) · [Experiment results](RESULTS.md)

## Install the local ranker

Use Python 3.11 or 3.12 in the environment that **executes the search script**. For virtio-fs this is the guest. From the repository root on Linux:

```bash
data="${XDG_DATA_HOME:-$HOME/.local/share}/mcpfs-semantic"
python3 -m venv "$data/venv"
"$data/venv/bin/pip" install -r examples/semantic-search/requirements.txt
export MCPFS_SEMANTIC_PYTHON="$data/venv/bin/python"
export MCPFS_SEMANTIC_MODEL="$data/e5-small-v2"
mkdir -p "$MCPFS_SEMANTIC_MODEL"
revision=ffb93f3bd4047442299a41ebb6fa998a38507c52
base="https://huggingface.co/intfloat/e5-small-v2/resolve/$revision"
curl -fL "$base/tokenizer.json" -o "$MCPFS_SEMANTIC_MODEL/tokenizer.json"
curl -fL "$base/onnx/model_qint8_avx512_vnni.onnx" -o "$MCPFS_SEMANTIC_MODEL/model.onnx"
```

The ranker verifies the two asset digests. Inference runs locally on CPU. The regular literal search runs with the standard MCPFS installation. [Pinned E5 model and license](https://huggingface.co/intfloat/e5-small-v2/tree/ffb93f3bd4047442299a41ebb6fa998a38507c52)

## Run the comparison

Build and mount the fixture on a FUSE-capable Linux host. This command runs in the foreground.

```bash
cargo build --locked -p mcpfs-fusefs
mkdir -p /tmp/mcpfs-semantic-demo
target/debug/mcpfs-fusefs mount stdio:// /tmp/mcpfs-semantic-demo -- python3 examples/semantic-search/server.py
```

In a shell with the two environment variables above, run:

```bash
mount_dir=/tmp/mcpfs-semantic-demo
"$mount_dir/search" --semantic --limit 3 "Which cache engine releases are available?"
python3 examples/semantic-search/evaluate.py "$mount_dir" --output /tmp/mcpfs-search-results.json
fusermount3 -u -- "$mount_dir"
```

The evaluator submits the same request to literal and semantic search through the mount and also computes BM25 over the same names and descriptions. `--tools` and `--queries` select another catalog and request file in the same formats, and `--methods` selects the rankers, for example `--methods literal bm25` where the E5 model is not installed. It records per-query candidates, target ranks, and overlap after splitting identifiers and case-folding. Related forms such as singulars and plurals count as distinct words. Both strict word overlap and overlap after dropping a fixed list of common words are reported.

## Ranking and limits

Each semantic search starts a Python process in the helper’s environment. It reads the tool names and descriptions from the mounted catalog snapshot. E5 encodes long descriptions in windows of up to 512 tokens and combines them into one vector per tool. Each query uses one window. The ranker scores the query against the tool vectors by cosine similarity. An exact tool identifier takes priority, including when a score cutoff is supplied.

The default vector cache lives under `$XDG_CACHE_HOME/mcpfs/semantic` or `~/.cache/mcpfs/semantic`. Its key includes the catalog text, encoder algorithm, model and tokenizer hashes, and runtime version. Set `MCPFS_SEMANTIC_CACHE` to a directory to relocate it, or to an empty string to disable it. The model itself is loaded on each invocation.

`--limit` accepts 1–50. `--min-score` can filter weak candidates. The default returns nearest neighbors even for an out-of-catalog request. Choose any cutoff using validation queries from the intended catalog. The benchmark uses the default.
