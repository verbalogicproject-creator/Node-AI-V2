"""Index compatibility must use bound content evidence, never filenames."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from tools.stage1_inventory import inventory, main


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old = self.root / 'old'
        self.new = self.root / 'new'
        self.old.mkdir()
        self.new.mkdir()
        self.source = self.old / 'same.db'
        with closing(sqlite3.connect(self.source)) as conn, conn:
            conn.executescript('CREATE TABLE nodes (id TEXT, name TEXT); CREATE TABLE edges (source TEXT, target TEXT); INSERT INTO nodes VALUES ("a","Alpha");')
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        shutil.copyfile(self.source, self.new / 'same.db')
        self.index = self.root / 'miner_results.db'
        with closing(sqlite3.connect(self.index)) as conn, conn:
            conn.execute('CREATE TABLE miner_runs (run_id TEXT, miner_name TEXT, source_kg TEXT, started_at REAL, completed_at REAL, source_sha256 TEXT)')
            conn.executemany('INSERT INTO miner_runs VALUES (?,?,?,?,?,?)', [
                ('bound', 'topology', str(self.source), 1, 2, self.digest),
                ('legacy', 'topology', str(self.source), 2, 3, None),
            ])

    def test_moved_identical_requires_bound_index_digest(self):
        before = {p: p.read_bytes() for p in (self.source, self.new / 'same.db', self.index)}
        report = inventory(self.new, [self.index])
        bound, legacy = report['indexes'][0]['runs']
        self.assertEqual(bound['candidates'][0]['index_status'], 'compatible')
        self.assertTrue(bound['candidates'][0]['source_bytes_equal_now'])
        self.assertEqual(legacy['candidates'][0]['index_status'], 'unverified')
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)

    def test_same_basename_changed_and_missing_source(self):
        with closing(sqlite3.connect(self.new / 'same.db')) as conn, conn:
            conn.execute('INSERT INTO nodes VALUES ("b","Beta")')
        report = inventory(self.new, [self.index])
        candidate = report['indexes'][0]['runs'][0]['candidates'][0]
        self.assertEqual(candidate['index_status'], 'stale')
        self.assertFalse(candidate['source_bytes_equal_now'])
        self.source.unlink()
        report = inventory(self.new, [self.index])
        self.assertEqual(report['indexes'][0]['runs'][0]['old_source']['status'], 'missing_or_not_file')
        self.assertFalse(self.source.exists())

    def test_missing_results_no_create_and_namespace_isolation(self):
        missing = self.root / 'missing.db'
        report = inventory(self.new, [missing, self.index])
        self.assertEqual(report['indexes'][0]['status'], 'unavailable')
        self.assertFalse(missing.exists())
        self.assertEqual(report['indexes'][1]['namespace'], str(self.root))

    def test_output_is_private_and_never_overwrites_inputs(self):
        import os
        output = self.root / 'report.json'
        self.assertEqual(main(['--kg-root', str(self.new), '--results-db', str(self.index), '--output', str(output)]), 0)
        if os.name != 'nt':
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(output.read_text())['schema_version'], 1)
        with self.assertRaises(FileExistsError):
            main(['--kg-root', str(self.new), '--output', str(output)])
        with self.assertRaises(SystemExit):
            main(['--kg-root', str(self.new), '--output', str(self.new / 'report.json')])

    def test_active_wal_prevents_qualification(self):
        target = self.new / 'same.db'
        conn = sqlite3.connect(target)
        self.addCleanup(conn.close)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('INSERT INTO nodes VALUES ("c","Gamma")')
        conn.commit()
        report = inventory(self.new, [self.index])
        self.assertEqual(report['indexes'][0]['runs'][0]['candidates'][0]['index_status'], 'unavailable')

    def test_retriever_results_access_is_read_only_and_missing_is_explicit(self):
        from tools.miner_retriever import MinerRetriever
        retriever = MinerRetriever.__new__(MinerRetriever)
        retriever._results_conn = None
        retriever.stage_diagnostics = {}
        missing = self.root / 'never-created.db'
        retriever.results_db_path = str(missing)
        self.assertFalse(retriever._open_results('dense'))
        self.assertEqual(retriever.stage_diagnostics['dense']['status'], 'unavailable')
        self.assertFalse(missing.exists())
        retriever.results_db_path = str(self.index)
        self.assertTrue(retriever._open_results('dense'))
        self.addCleanup(retriever._results_conn.close)
        with self.assertRaises(sqlite3.OperationalError):
            retriever._results_conn.execute('CREATE TABLE forbidden (id)')


if __name__ == '__main__':
    unittest.main()
