"""Run with the semantic-search requirements and MCPFS_SEMANTIC_MODEL installed."""

import os
from pathlib import Path
import runpy
import unittest

import numpy as np


ranker = Path(__file__).resolve().parents[2] / "vfs/src/semantic_search.py"
Encoder = runpy.run_path(str(ranker))["Encoder"]


class PassageEncodingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoder = Encoder(os.environ["MCPFS_SEMANTIC_MODEL"])

    def test_tail_after_shared_first_window_changes_embedding(self):
        shared = "record " * 510
        texts = [shared + "cat fur " * 150, shared + "rocket fuel " * 150]
        windows = list(self.encoder._windows(texts, "passage"))
        self.assertEqual([i for i, _, _ in windows], [0, 0, 1, 1])
        self.assertEqual(len(windows[0][2]), 512)
        self.assertEqual(windows[0][2], windows[2][2])
        for index, text in enumerate(texts):
            count = len(self.encoder.tokenizer.encode(text, add_special_tokens=False).ids)
            self.assertEqual(sum(n for i, n, _ in windows if i == index), count)
        vectors = self.encoder.encode(texts)
        np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6)
        self.assertLess(float(np.dot(vectors[0], vectors[1])), 0.999)

    def test_single_window_matches_standard_e5_pooling(self):
        text = "retrieve order history"
        encoded = self.encoder.tokenizer.encode("passage: " + text)
        ids = np.asarray([encoded.ids], dtype=np.int64)
        feeds = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "token_type_ids": np.zeros_like(ids),
        }
        (hidden,) = self.encoder.session.run(["last_hidden_state"], feeds)
        expected = hidden[0].mean(axis=0)
        expected /= np.linalg.norm(expected)
        np.testing.assert_allclose(self.encoder.encode([text])[0], expected, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
