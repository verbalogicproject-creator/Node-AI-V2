"""Command handler mixins for NodeAIREPL."""
from .dispatch_mixin import InputDispatchMixin
from .workspace_cmds import WorkspaceCommandsMixin
from .graph_cmds import GraphCommandsMixin
from .viz_cmds import VisualizationCommandsMixin
from .ml_cmds import MLCommandsMixin
from .pattern_cmds import PatternCommandsMixin
from .perceptual_cmds import PerceptualCommandsMixin
from .kg_mgmt_cmds import KGManagementCommandsMixin
from .ai_cmds import AICommandsMixin
from .auth_cmds import AuthCommandsMixin
from .interview_cmds import InterviewCommandsMixin
from .collab_cmds import CollabCommandsMixin
from .session_cmds import SessionCommandsMixin
from .system_cmds import SystemCommandsMixin
from .tools_cmds import ToolsCommandsMixin
from .governance_cmds import GovernanceCommandsMixin
from .local_workflows_cmds import LocalWorkflowsCommandsMixin
from .os_cmds import OSCommandsMixin

__all__ = [
    "InputDispatchMixin",
    "WorkspaceCommandsMixin",
    "GraphCommandsMixin",
    "VisualizationCommandsMixin",
    "MLCommandsMixin",
    "PatternCommandsMixin",
    "PerceptualCommandsMixin",
    "KGManagementCommandsMixin",
    "AICommandsMixin",
    "AuthCommandsMixin",
    "InterviewCommandsMixin",
    "CollabCommandsMixin",
    "SessionCommandsMixin",
    "SystemCommandsMixin",
    "ToolsCommandsMixin",
    "GovernanceCommandsMixin",
    "LocalWorkflowsCommandsMixin",
    "OSCommandsMixin",
]
