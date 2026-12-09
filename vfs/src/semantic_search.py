"""Rank tool paths from an MCPFS search snapshot with local E5 embeddings."""

import argparse
from dataclasses import dataclass
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import unquote

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


# intfloat/e5-small-v2, revision ffb93f3bd4047442299a41ebb6fa998a38507c52.
# Install the official onnx/model_qint8_avx512_vnni.onnx export as model.onnx.
MODEL_SHA = "ac5f66639a9975db4cbf37f0bc9322eb1459920cc3c8f854caef822a9a652997"
TOKENIZER_SHA = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
DIMENSION = 384
BATCH = 16
MODEL_TOKENS = 512


class Encoder:
    def __init__(self, model_dir):
        model = Path(model_dir) / "model.onnx"
        tokenizer = Path(model_dir) / "tokenizer.json"
        for path, expected in ((model, MODEL_SHA), (tokenizer, TOKENIZER_SHA)):
            with path.open("rb") as reader:
                digest = hashlib.file_digest(reader, "sha256").hexdigest()
            if digest != expected:
                raise ValueError(f"unexpected SHA-256 for {path}; install the pinned E5 export")
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.cls_id = self.tokenizer.token_to_id("[CLS]")
        self.sep_id = self.tokenizer.token_to_id("[SEP]")
        self.pad_id = self.tokenizer.token_to_id("[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(os.cpu_count() or 1, 4)
        self.session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )

    def _token_ids(self, text):
        # Keep tokenizer scratch bounded for large descriptions. Prefer whole words
        # at block boundaries, including on inputs with newlines rather than spaces.
        start = 0
        while start < len(text):
            end = min(start + 8192, len(text))
            if end < len(text):
                end = next(
                    (pos + 1 for pos in range(end - 1, start - 1, -1) if text[pos].isspace()),
                    end,
                )
            yield from self.tokenizer.encode(text[start:end], add_special_tokens=False).ids
            start = end

    def _windows(self, texts, prefix):
        header = [self.cls_id, *self.tokenizer.encode(prefix + ":", add_special_tokens=False).ids]
        capacity = MODEL_TOKENS - len(header) - 1
        for index, text in enumerate(texts):
            tokens = self._token_ids(text)
            window = list(islice(tokens, capacity))
            while True:
                # Each window gets its own E5 prefix and BERT special tokens.
                yield index, max(len(window), 1), [*header, *window, self.sep_id]
                if prefix == "query" or len(window) < capacity:
                    break
                window = list(islice(tokens, capacity))
                if not window:
                    break

    def encode(self, texts, prefix="passage"):
        """Return one unit vector per text, weighting passage windows by content length."""
        if prefix not in ("passage", "query"):
            raise ValueError("E5 expects a passage or query prefix")
        vectors = np.zeros((len(texts), DIMENSION), dtype=np.float32)
        windows = self._windows(texts, prefix)
        while batch := list(islice(windows, BATCH)):
            shape = (len(batch), max(len(ids) for _, _, ids in batch))
            input_ids = np.full(shape, self.pad_id, dtype=np.int64)
            mask = np.zeros(shape, dtype=np.int64)
            for row, (_, _, ids) in enumerate(batch):
                input_ids[row, : len(ids)] = ids
                mask[row, : len(ids)] = 1
            feeds = {
                "input_ids": input_ids,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask),
            }
            (hidden,) = self.session.run(["last_hidden_state"], feeds)
            pooled = np.einsum("bsh,bs->bh", hidden, mask.astype(np.float32))
            pooled /= mask.sum(axis=1, keepdims=True)
            pooled /= np.linalg.norm(pooled, axis=1, keepdims=True)
            for (index, weight, _), vector in zip(batch, pooled):
                vectors[index] += weight * vector
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors


@dataclass(frozen=True)
class Tool:
    path: str
    passage: str
    identifiers: tuple


def read_catalog(path):
    tools = []
    with Path(path).open(encoding="utf-8") as catalog:
        for line in catalog:
            if not line.startswith("#["):
                continue
            path, searchable = json.loads(line[1:])
            namespace, _, display = path.partition("/")
            if namespace != "tools" or not display or "/" in display:
                continue
            # Colon qualifies colliding names. Literal colons in names are percent-encoded.
            basename = unquote(display.split(":", 1)[-1]).casefold()
            identifiers = [path.casefold(), display.casefold(), basename]
            fields = searchable.split("\0")
            if display.startswith("~sha256-") and len(fields) > 1:
                identifiers.append(fields[1].casefold())
            passage = " ".join(" ".join(field.split()) for field in fields if field)
            tools.append(Tool(path, passage, tuple(identifiers)))
    return tools


def catalog_vectors(encoder, tools):
    # One immutable file per ordered set of passages. Overlapping writers publish
    # complete arrays atomically. Only vectors are persisted, with owner-only mode.
    passages = [tool.passage for tool in tools]
    digest = hashlib.sha256(f"e5-window-mean-v2:{MODEL_SHA}:{TOKENIZER_SHA}:{ort.__version__}".encode())
    for passage in passages:
        encoded = passage.encode()
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    configured = os.environ.get("MCPFS_SEMANTIC_CACHE")
    if configured == "":
        return encoder.encode(passages)
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    directory = Path(configured) if configured else base / "mcpfs" / "semantic"
    cache = directory / (digest.hexdigest() + ".npy")
    try:
        vectors = np.load(cache, allow_pickle=False, mmap_mode="r")
        if vectors.shape == (len(tools), DIMENSION) and vectors.dtype == np.float32:
            return vectors
    except (OSError, ValueError, EOFError):
        pass
    vectors = encoder.encode(passages)
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
            temporary = Path(out.name)
            try:
                np.save(out, vectors, allow_pickle=False)
                out.close()
                temporary.replace(cache)
            finally:
                temporary.unlink(missing_ok=True)
    except OSError:
        pass  # Read-only guests can rank in memory.
    return vectors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("limit", type=int)
    parser.add_argument("query")
    parser.add_argument("min_score", type=float, nargs="?")
    args = parser.parse_args()
    if args.limit < 1 or not args.query.strip():
        parser.error("provide a positive result limit and a nonempty query")
    if args.min_score is not None and not -1 <= args.min_score <= 1:
        parser.error("min_score must be a cosine similarity between -1 and 1")
    model = os.environ.get("MCPFS_SEMANTIC_MODEL")
    if not model:
        parser.error("set MCPFS_SEMANTIC_MODEL to the local E5 model directory")
    tools = read_catalog(args.catalog)
    if not tools:
        return
    encoder = Encoder(model)
    vectors = catalog_vectors(encoder, tools)
    query = args.query.strip()
    query_vector = encoder.encode([query], prefix="query")[0]
    scores = np.einsum("ij,j->i", vectors, query_vector)
    exact = query.casefold()
    hits = [
        (exact in tool.identifiers, float(score), tool.path)
        for tool, score in zip(tools, scores)
        if args.min_score is None or score >= args.min_score or exact in tool.identifiers
    ]
    hits.sort(key=lambda hit: (not hit[0], -hit[1], hit[2]))
    for _, _, path in hits[: args.limit]:
        print(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f"mcpfs: semantic search: {error}")
