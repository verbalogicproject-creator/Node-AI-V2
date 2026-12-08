"""State path collision guards do not mutate graphs or create missing files."""
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import tempfile
import unittest

from repl.state_safety import assert_safe_state_target


class StateSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.graph = self.root / 'source.db'
        with closing(sqlite3.connect(self.graph)) as conn, conn:
            conn.execute('CREATE TABLE nodes (id TEXT)')
        self.before = self.graph.read_bytes()

    def tearDown(self):
        self.assertEqual(self.graph.read_bytes(), self.before)

    def test_direct_symlink_and_hardlink_are_rejected(self):
        candidates = [self.graph]
        symlink = self.root / 'state-link'
        try:
            symlink.symlink_to(self.graph)
            candidates.append(symlink)
        except OSError:
            if os.name != 'nt':
                raise
        hardlink = self.root / 'state-hardlink'
        os.link(self.graph, hardlink)
        candidates.append(hardlink)
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaisesRegex(ValueError, 'aliases'):
                assert_safe_state_target(candidate, [self.graph])

    def test_inactive_graph_schemas_are_rejected(self):
        for table in ('nodes', 'unified_nodes', 'entities', 'kg_nodes', 'kg_entities', 'content_nodes'):
            graph = self.root / (table + '.db')
            with closing(sqlite3.connect(graph)) as conn, conn:
                conn.execute(f'CREATE TABLE {table} (id TEXT)')
            before = graph.read_bytes()
            with self.subTest(table=table), self.assertRaisesRegex(ValueError, 'graph tables'):
                assert_safe_state_target(graph)
            self.assertEqual(graph.read_bytes(), before)

    def test_valid_state_and_missing_target_are_accepted_without_changes(self):
        state = self.root / 'state.db'
        with closing(sqlite3.connect(state)) as conn, conn:
            conn.execute('CREATE TABLE interaction_log (id INTEGER)')
        before = state.read_bytes()
        self.assertEqual(assert_safe_state_target(state, [self.graph]), state)
        self.assertEqual(state.read_bytes(), before)
        missing = self.root / 'missing' / 'state.db'
        self.assertEqual(assert_safe_state_target(missing, [self.graph]), missing)
        self.assertFalse(missing.parent.exists())
        history = self.root / 'history'
        history.write_text('query caching\n')
        self.assertEqual(assert_safe_state_target(history, [self.graph]), history)
        self.assertEqual(history.read_text(), 'query caching\n')

    def test_protected_missing_source_and_directory_are_rejected(self):
        missing = self.root / 'future-graph.db'
        with self.assertRaisesRegex(ValueError, 'aliases'):
            assert_safe_state_target(missing, [missing])
        self.assertFalse(missing.exists())
        with self.assertRaisesRegex(ValueError, 'regular file'):
            assert_safe_state_target(self.root)


if __name__ == '__main__':
    unittest.main()
