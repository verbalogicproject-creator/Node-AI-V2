#!/data/data/com.termux/files/usr/bin/bash

# Context Packets Management - Shell Aliases
# Source this file in your ~/.bashrc: source ~/path/to/context_aliases.sh

CONTEXT_DIR="/storage/emulated/0/Download/synthesis-rules"

# Show all context packets (Phase 1)
alias show-contexts='bash $CONTEXT_DIR/tools/show_context_packets.sh'
alias contexts='bash $CONTEXT_DIR/tools/show_context_packets.sh'
alias ctx='bash $CONTEXT_DIR/tools/show_context_packets.sh'

# Quick access to registry
alias edit-registry='vim $CONTEXT_DIR/CONTEXT_PACKETS_REGISTRY.md'
alias view-registry='cat $CONTEXT_DIR/CONTEXT_PACKETS_REGISTRY.md'

# Phase 2 (when implemented)
# alias ctx-interactive='bash $CONTEXT_DIR/tools/context_menu.sh'

# Context Management Tool (fzf)
alias manage-contexts='bash $CONTEXT_DIR/tools/manage_contexts.sh'
alias ctx-manage='bash $CONTEXT_DIR/tools/manage_contexts.sh'

# Helper: List all context files
alias list-contexts='ls -lh $CONTEXT_DIR/*_CONTEXT.md $CONTEXT_DIR/*_STATUS.md $CONTEXT_DIR/*_CONCEPT.md 2>/dev/null'

# Helper: Search contexts
alias search-contexts='grep -r "Context Packet" $CONTEXT_DIR/*.md'

echo "✅ Context management aliases loaded!"
echo "   View: show-contexts, contexts, ctx"
echo "   Manage: manage-contexts, ctx-manage"
echo "   Registry: edit-registry, view-registry"
