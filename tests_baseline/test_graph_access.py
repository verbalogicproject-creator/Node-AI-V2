"""Baseline schema and source immutability regressions (stdlib unittest)."""
import hashlib
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from repl.graph_access import GraphSchemaError, inspect_graph, open_graph_connection
from repl.commands.query import QueryCommand
from repl.commands.traverse import TraverseCommand
from repl.commands.path import execute_path, load_graph_from_db
from tools.universal_graph_adapter import UniversalGraphAdapter


class GraphAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.paths = []
        for index, (nt, et, nid, ntype, src, tgt, etype) in enumerate([
            ('nodes', 'edges', 'id', 'type', 'from_node', 'to_node', 'type'),
            ('unified_nodes', 'unified_edges', 'node_id', 'node_type', 'source_node_id', 'target_node_id', 'edge_type'),
            ('nodes', 'edges', 'node_id', 'node_type', 'source_node_id', 'target_node_id', 'edge_type'),
        ]):
            special = '#%' if os.name == 'nt' else '#?'
            path = Path(self.temp.name) / f'graph {index} {special}.db'
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.execute(f'CREATE TABLE {nt} ({nid} TEXT PRIMARY KEY, name TEXT, {ntype} TEXT, description TEXT, metadata TEXT)')
                conn.execute(f'CREATE TABLE {et} ({src} TEXT, {tgt} TEXT, {etype} TEXT)')
                conn.executemany(f'INSERT INTO {nt} VALUES (?,?,?,?,?)', [
                    ('a', 'Alpha', 'tool', 'alpha description', '{}'),
                    ('b', 'Beta', 'tool', None, '{}'),
                    ('c', 'Gamma', 'topic', 'gamma description', '{}'),
                ])
                conn.executemany(f'INSERT INTO {et} VALUES (?,?,?)', [
                    ('a', 'b', 'requires'), ('a', 'b', 'enables'), ('b', 'c', 'uses'),
                ])
            self.paths.append(path)

    def test_normalization_query_and_source_immutability(self):
        for path in self.paths:
            with self.subTest(path=path):
                before = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertTrue(inspect_graph(path)['supported'])
                conn = open_graph_connection(path)
                self.addCleanup(conn.close)
                node = dict(conn.execute("SELECT * FROM nodes WHERE id='b'").fetchone())
                self.assertEqual(node['description'], '')
                self.assertEqual(node['metadata'], '{}')
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM edges').fetchone()[0], 3)
                edge = dict(conn.execute('SELECT * FROM edges LIMIT 1').fetchone())
                self.assertEqual((edge['from_node'], edge['source'], edge['target'], edge['weight']), ('a', 'a', 'b', 1.0))
                for sql in ["CREATE TABLE main.forbidden (id)", "DELETE FROM main." + inspect_graph(path)['node_table'], "CREATE TEMP TABLE forbidden (id)"]:
                    with self.assertRaises(sqlite3.OperationalError):
                        conn.execute(sql)
                command = QueryCommand(str(path))
                self.addCleanup(command.close)
                self.assertEqual(command.search('Alpha')[0]['id'], 'a')
                self.assertEqual(command.search('Alpha', node_type='topic'), [])
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)

    def test_directions_paths_and_parallel_relationships(self):
        for path in self.paths:
            with self.subTest(path=path):
                command = TraverseCommand(str(path))
                self.addCleanup(command.close)
                incoming = command.traverse('b', direction='incoming')
                self.assertEqual({(e['from'], e['to'], e['type']) for e in incoming['edges']},
                                 {('a', 'b', 'requires'), ('a', 'b', 'enables')})
                both = command.traverse('b', direction='both')
                self.assertEqual({(e['from'], e['to']) for e in both['edges']}, {('a', 'b'), ('b', 'c')})
                self.assertEqual(command.traverse('a', depth=2)['stats']['nodes_visited'], 3)
                self.assertEqual(command.traverse('a', edge_type='requires')['stats']['edges_traversed'], 1)
                self.assertEqual(command.traverse('a', depth=0)['stats']['nodes_visited'], 1)
                with self.assertRaises(ValueError):
                    command.traverse('a', direction='sideways')
                graph = load_graph_from_db(path)
                self.assertEqual(graph.number_of_edges(), 3)
                result = execute_path(path, 'a', 'c')
                self.assertEqual(result['path'], ['a', 'b', 'c'])
                self.assertEqual(result['path_edges'][0]['relationships'], ['enables', 'requires'])
                self.assertIn('error', execute_path(path, 'c', 'a'))
                self.assertIn('error', execute_path(path, 'a', 'c', weighted=True))

    def test_missing_and_unsupported_databases(self):
        missing = Path(self.temp.name) / 'missing.db'
        for constructor in (open_graph_connection, UniversalGraphAdapter, QueryCommand, TraverseCommand):
            with self.assertRaises(FileNotFoundError):
                constructor(missing)
            self.assertFalse(missing.exists())
        utility = Path(self.temp.name) / 'cache.db'
        with closing(sqlite3.connect(utility)) as conn, conn:
            conn.execute('CREATE TABLE cache (key TEXT)')
        self.assertFalse(inspect_graph(utility)['supported'])
        with self.assertRaises(GraphSchemaError):
            open_graph_connection(utility)

    def test_missing_tfidf_is_an_error_not_a_search_hit(self):
        command = QueryCommand(str(self.paths[0]))
        self.addCleanup(command.close)
        # Independent of whether optional numpy/TF-IDF dependencies are installed.
        with patch('repl.commands.query.TFIDFIndexer', None):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                command.search('Alpha', mode='semantic')
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                command.search('Alpha', mode='hybrid')
        from repl.commands.query import TFIDFIndexer
        if TFIDFIndexer is not None:
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, 'index unavailable'):
                    command.search('Alpha', mode='semantic')
                self.assertIsNone(command.tfidf_indexer)
            indexer = TFIDFIndexer(self.paths[0], read_only=True)
            self.addCleanup(indexer.close)
            with self.assertRaises(sqlite3.OperationalError):
                indexer.conn.execute('CREATE TABLE forbidden (id)')


if __name__ == '__main__':
    unittest.main()
