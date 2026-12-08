"""Replay/export must not depend on untracked sys.path compatibility hacks."""
import ast
import inspect
import textwrap

import pytest

from node_ai_repl import NodeAIREPL


@pytest.mark.parametrize("method_name", ["do_replay", "do_export"])
def test_replayer_import_is_package_qualified(method_name):
    method_obj = getattr(NodeAIREPL, method_name)
    source = textwrap.dedent(inspect.getsource(method_obj))
    method = ast.parse(source).body[0]
    imports = [
        node for node in ast.walk(method)
        if isinstance(node, ast.ImportFrom)
        and any(alias.name == "SessionReplayer" for alias in node.names)
    ]
    assert len(imports) == 1
    assert imports[0].module == "tools.session_replayer"
