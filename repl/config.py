"""REPL configuration dataclass and path resolution."""
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


@dataclass
class REPLConfig:
    """
    REPL configuration.

    Database Paths (configurable via shared_config.py or environment variables):
        db_path: Node-AI database with ML features (embeddings, UMAP, TF-IDF)
        unified_db_path: Cross-domain unified KG for 220D integration
        error_db_path: Error logging database

    Environment Variables:
        NLKE_NODE_AI_DB: Override db_path
        NLKE_UNIFIED_DB: Override unified_db_path
        NLKE_ERROR_DB: Override error_db_path
    """
    # Primary database (Node-AI with ML features)
    db_path: Optional[str] = None
    # Cross-domain unified KG (for 220D integration with eco-system)
    unified_db_path: Optional[str] = None
    # Error logging
    error_db_path: Optional[str] = None
    state_dir: Optional[str] = None
    history_file: Optional[str] = None
    prompt: str = "nai> "
    intro_message: str = ""  # Boot greeting displayed separately (Week 10)
    commands: List[str] = None
    # Feature flags for 220D integration
    enable_220d_scoring: bool = False  # Will be enabled in Phase 3

    def __post_init__(self):
        from shared_config import get_kg_paths
        from node_ai_runtime import state_dir

        paths = get_kg_paths()
        self.db_path = str(Path(self.db_path or paths.node_ai).expanduser().resolve())
        self.unified_db_path = str(Path(self.unified_db_path or paths.unified_master).expanduser().resolve())
        self.state_dir = str(Path(self.state_dir or state_dir()).expanduser().resolve())
        self.error_db_path = str(
            Path(
                self.error_db_path
                or (paths.error_db if self.state_dir == str(state_dir()) else Path(self.state_dir) / "error.db")
            )
            .expanduser()
            .resolve()
        )
        self.history_file = str(Path(self.history_file or Path(self.state_dir) / "history").expanduser().resolve())
        if self.commands is None:
            self.commands = [
                'query', 'visualize', 'visualize_3d', 'traverse', 'compose', 'pattern',
                'path', 'cluster', 'generate', 'learn',
                'focus', 'show', 'follow', 'back',
                'predict',
                'replay', 'export',
                'errors', 'help', 'exit', 'clear', 'stats', 'benchmark',
                'list_kgs', 'use', 'current_kg', 'explore',
                'chat', 'ask', 'codegen', 'viz3d', 'ai_stats', 'haiku_stats',
                'auth', 'model',
                'os', 'agent', 'agent_mode', 'summarize', 'scaffold', 'review',
            ]
