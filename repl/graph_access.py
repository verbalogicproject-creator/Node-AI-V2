"""Read-only source access with connection-local normalized graph views."""
from pathlib import Path
import sqlite3

from tools.universal_graph_adapter import UniversalGraphAdapter


class GraphSchemaError(ValueError):
    """The source cannot supply the supported graph contract."""


def _quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def inspect_graph(db_path):
    """Inspect capabilities without loading nodes or changing the database."""
    adapter = UniversalGraphAdapter(str(db_path))
    try:
        result = dict(adapter.schema)
        reason = None
        if not result.get('node_table') or not result.get('node_id_col'):
            reason = 'No supported node table with a stable node identifier'
        elif result.get('edge_table') and not (result.get('edge_src') and result.get('edge_tgt')):
            reason = 'Edge table requires an unsupported endpoint mapping'
        result.update(supported=reason is None, reason=reason)
        return result
    finally:
        adapter.close()


def open_graph_connection(db_path):
    """Return a read-only SQLite Row connection with TEMP nodes/edges aliases.

    Source tables are URI mode=ro; query_only also prevents writes via attached
    databases. Views retain extra columns and every original relationship row.
    """
    schema = inspect_graph(db_path)
    if not schema['supported']:
        raise GraphSchemaError(f"Unsupported graph {db_path}: {schema['reason']}")
    path = Path(db_path).expanduser().resolve(strict=True)
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    try:
        def view(name, table, aliases):
            columns = [r[1] for r in conn.execute(f'PRAGMA main.table_info({_quote(table)})')] if table else []
            names = {key.lower() for key in aliases}
            expressions = [f'{value} AS {_quote(key)}' for key, value in aliases.items()]
            expressions += [_quote(column) for column in columns if column.lower() not in names]
            source = f' FROM main.{_quote(table)}' if table else ' WHERE 0'
            conn.execute(f'CREATE TEMP VIEW {_quote(name)} AS SELECT {", ".join(expressions)}{source}')

        def field(column, fallback):
            return f'COALESCE({_quote(column)}, {fallback})' if column else fallback

        nc = [r[1] for r in conn.execute(f'PRAGMA main.table_info({_quote(schema["node_table"])})')]
        pick = UniversalGraphAdapter._pick
        node_id = _quote(schema['node_id_col'])
        view('nodes', schema['node_table'], {
            'id': node_id,
            'name': field(schema.get('node_name_col'), f'CAST({node_id} AS TEXT)'),
            'type': field(schema.get('node_type_col'), "'unknown'"),
            'description': field(pick(nc, ['description', 'summary', 'content']), "''"),
            'source_kg': field(pick(nc, ['source_kg', 'domain']), "'unknown'"),
        })
        src = _quote(schema['edge_src']) if schema.get('edge_src') else 'NULL'
        tgt = _quote(schema['edge_tgt']) if schema.get('edge_tgt') else 'NULL'
        view('edges', schema.get('edge_table'), {
            'from_node': src, 'to_node': tgt, 'source': src, 'target': tgt,
            'type': field(schema.get('edge_type_col'), "'edge'"),
            'weight': field(schema.get('edge_weight_col'), '1.0'),
        })
        conn.execute('PRAGMA query_only=ON')
        return conn
    except Exception:
        conn.close()
        raise
