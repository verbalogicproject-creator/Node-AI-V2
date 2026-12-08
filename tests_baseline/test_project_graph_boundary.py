"""Project graph queries fail closed unless derived-state lineage is verified."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import project_graph_query as boundary  # noqa: E402
from base_miner import BaseMiner  # noqa: E402
from miner_retriever import Evidence, MinerRetriever, RetrievalHit  # noqa: E402
from tool_signature_embed_24d import ToolSignatureEmbedder  # noqa: E402


class ProjectGraphBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.root = Path(self.tempdir.name)
        self.graph = self.root / "graph.db"
        with closing(sqlite3.connect(self.graph)) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE nodes (
                    id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT
                );
                CREATE TABLE edges (
                    source TEXT, target TEXT, edge_type TEXT, weight REAL
                );
                INSERT INTO nodes VALUES
                    ('a', 'Caching Guide', 'document', 'offline prompt caching'),
                    ('b', 'Development', 'topic', 'local development workflow');
                INSERT INTO edges VALUES ('a', 'b', 'supports', 1.0);
                """
            )
        self.results = self.root / "results.db"
        with closing(sqlite3.connect(self.results)) as connection, connection:
            connection.execute("CREATE TABLE marker (value TEXT)")

    def _snapshot(self, *, lineage_status: str | None) -> None:
        graph_digest = "sha256:" + hashlib.sha256(self.graph.read_bytes()).hexdigest()
        with closing(sqlite3.connect(self.results)) as connection, connection:
            if lineage_status is None:
                connection.execute(
                    "CREATE TABLE project_embedding_snapshots ("
                    "source_kg TEXT PRIMARY KEY, graph_digest TEXT, "
                    "migrated_at REAL, source_results_db TEXT)"
                )
                connection.execute(
                    "INSERT INTO project_embedding_snapshots VALUES (?, ?, 1, ?)",
                    (str(self.graph), graph_digest, str(self.results)),
                )
            else:
                connection.execute(
                    "CREATE TABLE project_embedding_snapshots ("
                    "source_kg TEXT PRIMARY KEY, graph_digest TEXT, "
                    "migrated_at REAL, source_results_db TEXT, lineage_status TEXT)"
                )
                connection.execute(
                    "INSERT INTO project_embedding_snapshots VALUES (?, ?, 1, ?, ?)",
                    (str(self.graph), graph_digest, str(self.results), lineage_status),
                )

    def test_matching_legacy_snapshot_still_disables_derived_legs(self):
        self._snapshot(lineage_status=None)
        captured = {}

        class FakeRetriever:
            def __init__(self, *_args, **_kwargs):
                self.stage_diagnostics = {"dense": {"status": "unused"}}

            def query(self, _text, **options):
                captured.update(options)
                return []

            def close(self):
                pass

        with mock.patch.object(boundary, "MinerRetriever", FakeRetriever):
            result = boundary._query(
                {
                    "id": "legacy",
                    "kg": str(self.graph),
                    "query": "caching",
                    "options": {
                        "useDense": True,
                        "useGraph": True,
                        "useNode2vec": True,
                        "useRerank": False,
                    },
                },
                str(self.results),
                0.5,
            )
        self.assertFalse(result["derivedStateUsed"])
        self.assertEqual(
            result["embeddingSnapshot"]["lineageStatus"], "legacy-unverified"
        )
        self.assertTrue(result["embeddingSnapshot"]["contentDigestMatches"])
        self.assertFalse(captured["use_dense"])
        self.assertFalse(captured["use_graph"])
        self.assertFalse(captured["use_n2v"])
        self.assertFalse(captured["use_rerank"])
        self.assertIn("dense", result["stageDiagnostics"])

    def test_verified_matching_snapshot_allows_requested_derived_legs(self):
        self._snapshot(lineage_status="verified")
        captured = {}

        class FakeRetriever:
            def __init__(self, *_args, **_kwargs):
                self.stage_diagnostics = {}

            def query(self, _text, **options):
                captured.update(options)
                return []

            def close(self):
                pass

        with mock.patch.object(boundary, "MinerRetriever", FakeRetriever):
            result = boundary._query(
                {
                    "id": "verified",
                    "kg": str(self.graph),
                    "query": "caching",
                    "options": {
                        "useDense": True,
                        "useGraph": True,
                        "useNode2vec": True,
                        "useRerank": False,
                    },
                },
                str(self.results),
                0.5,
            )
        self.assertTrue(result["derivedStateUsed"])
        self.assertTrue(captured["use_dense"])
        self.assertTrue(captured["use_graph"])
        self.assertTrue(captured["use_n2v"])

    def test_json_boundary_is_read_only_and_returns_cited_bm25_hit(self):
        before = {path: path.read_bytes() for path in (self.graph, self.results)}
        request = {
            "version": boundary.REQUEST_VERSION,
            "resultsDb": str(self.results),
            "queries": [{
                "id": "q1",
                "kg": str(self.graph),
                "query": "caching",
                "k": 2,
                "options": {
                    "useDense": False,
                    "useGraph": False,
                    "useNode2vec": False,
                    "useRerank": False,
                },
            }],
        }
        process = subprocess.run(
            [sys.executable, str(TOOLS / "project_graph_query.py")],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        response = json.loads(process.stdout)
        self.assertEqual(response["version"], boundary.RESPONSE_VERSION)
        self.assertFalse(response["queries"][0]["derivedStateUsed"])
        self.assertEqual(response["queries"][0]["hits"][0]["node_id"], "a")
        self.assertEqual(
            response["queries"][0]["hits"][0]["evidence"][0]["source"],
            "bm25",
        )
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_migration_marks_lineage_unverified_and_preserves_source(self):
        source = self.root / "combined.db"
        destination = self.root / "derived.db"
        ledger = self.root / "ledger.db"
        with closing(sqlite3.connect(source)) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE miner_runs (
                    run_id TEXT PRIMARY KEY, miner_name TEXT, source_kg TEXT,
                    schema_name TEXT, started_at REAL, completed_at REAL,
                    node_count INTEGER, edge_count INTEGER, result_summary TEXT
                );
                CREATE TABLE structural_embed_50d (
                    run_id TEXT, node_id TEXT, vector_json TEXT
                );
                INSERT INTO miner_runs VALUES
                    ('embed', 'structural_embed', 'GRAPH', 'node-ai', 1, 2, 2, 1, '{}'),
                    ('topo', 'topology', 'GRAPH', 'node-ai', 1, 2, 2, 1, '{}');
                INSERT INTO structural_embed_50d VALUES ('embed', 'a', '[1.0]');
                """.replace("GRAPH", str(self.graph))
            )
        before = source.read_bytes()
        process = subprocess.run(
            [
                sys.executable,
                str(TOOLS / "migrate_project_embedding_state.py"),
                "--source", str(source),
                "--destination", str(destination),
                "--ledger-output", str(ledger),
            ],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(source.read_bytes(), before)
        with closing(sqlite3.connect(destination)) as connection:
            snapshot = connection.execute(
                "SELECT graph_digest, lineage_status "
                "FROM project_embedding_snapshots"
            ).fetchone()
            runs = connection.execute(
                "SELECT run_id FROM miner_runs ORDER BY run_id"
            ).fetchall()
        self.assertEqual(snapshot[1], "migration-unverified")
        self.assertEqual(
            snapshot[0],
            "sha256:" + hashlib.sha256(self.graph.read_bytes()).hexdigest(),
        )
        self.assertEqual(runs, [("embed",)])
        with closing(sqlite3.connect(ledger)) as connection:
            self.assertEqual(
                connection.execute("SELECT run_id FROM miner_runs").fetchall(),
                [("topo",)],
            )

    def test_migration_rejects_output_collision(self):
        process = subprocess.run(
            [
                sys.executable,
                str(TOOLS / "migrate_project_embedding_state.py"),
                "--source", str(self.results),
                "--destination", str(self.results),
                "--ledger-output", str(self.root / "ledger.db"),
            ],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(process.returncode, 2)
        self.assertIn("must be distinct files", process.stderr)
        self.assertFalse((self.root / "ledger.db").exists())


class MinerSuiteQualificationTests(unittest.TestCase):
    def test_run_ids_do_not_collide_within_one_second(self):
        miner = BaseMiner.__new__(BaseMiner)
        miner.kg_path = "/tmp/example.db"
        first = miner._make_run_id()
        second = miner._make_run_id()
        self.assertNotEqual(first, second)

    def test_design_token_shingles_are_independent_of_python_hash_seed(self):
        command = [
            sys.executable,
            "-c",
            (
                "import json; "
                "from design_token_embed_16d import _shingle_tf; "
                "print(json.dumps(_shingle_tf('--ls-dark-primary')))"
            ),
        ]
        outputs = []
        for seed in ("1", "987654"):
            environment = dict(os.environ)
            environment["PYTHONHASHSEED"] = seed
            environment["PYTHONPATH"] = str(TOOLS)
            process = subprocess.run(
                command,
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
                env=environment,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            outputs.append(process.stdout)
        self.assertEqual(outputs[0], outputs[1])

    def test_tool_signature_supports_normalized_edge_columns_read_only(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root))
        graph = root / "tools.db"
        results = root / "results.db"
        with closing(sqlite3.connect(graph)) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE nodes (
                    id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT
                );
                CREATE TABLE edges (
                    from_node TEXT, to_node TEXT, type TEXT, weight REAL
                );
                INSERT INTO nodes VALUES
                    ('tool:one', 'read_files', 'tool', 'read files'),
                    ('field:path', 'path', 'tool_field', 'zod_type=string');
                INSERT INTO edges VALUES
                    ('tool:one', 'field:path', 'has_field', 1.0);
                """
            )
        before = graph.read_bytes()
        miner = ToolSignatureEmbedder(str(graph), str(results))
        try:
            summary = miner.run()
        finally:
            miner.close()
        self.assertEqual(summary["tools"], 1)
        self.assertEqual(graph.read_bytes(), before)
        with closing(sqlite3.connect(results)) as connection:
            row = connection.execute(
                "SELECT node_id, field_count FROM tool_signature_embed_24d"
            ).fetchone()
        self.assertEqual(row, ("tool:one", 1))


class MinerRetrieverHardeningTests(unittest.TestCase):
    @staticmethod
    def _hit(node_id: str, rank: int, source: str) -> RetrievalHit:
        return RetrievalHit(
            node_id=node_id,
            name=node_id,
            type="test",
            description="",
            score=1.0,
            rank=rank,
            evidence=[Evidence(source, [node_id], "match", source)],
        )

    def test_rrf_reports_all_contributing_pool_names(self):
        retriever = MinerRetriever.__new__(MinerRetriever)
        hit = self._hit("a", 0, "bm25")
        graph = self._hit("a", 0, "graph_signal")
        fused = retriever._rrf_fuse(
            [("bm25", 1.0, [hit]), ("graph", 0.5, [graph])]
        )
        rationale = next(
            item.rationale for item in fused[0].evidence
            if item.source == "rrf_fusion"
        )
        self.assertIn("2 legs (bm25, graph)", rationale)

    def test_reranker_ignores_invalid_indexes_and_handles_extreme_logits(self):
        retriever = MinerRetriever.__new__(MinerRetriever)
        retriever.rerank_url = "http://localhost:8144"
        retriever.rerank_timeout = 0.1
        hit = self._hit("a", 7, "bm25")

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps({
                    "results": [
                        {"index": -1, "relevance_score": 99},
                        {"index": 0, "relevance_score": -1000},
                        {"index": 0, "relevance_score": 2},
                    ]
                }).encode()

        with mock.patch("urllib.request.urlopen", return_value=Response()):
            reranked = retriever._rerank("query", [hit], top_n=1)
        self.assertEqual([item.node_id for item in reranked], ["a"])
        self.assertEqual(reranked[0].rank, 0)
        self.assertEqual(reranked[0].score, 0.0)
        rationale = next(
            item.rationale for item in reranked[0].evidence
            if item.source == "rerank"
        )
        self.assertIn("from #7 to #0", rationale)


if __name__ == "__main__":
    unittest.main()
