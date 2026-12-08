#!/data/data/com.termux/files/usr/bin/bash

# Context Packets Registry Viewer - Phase 1 (Numbered Menu)
# Usage: ./show_context_packets.sh

REGISTRY="/storage/emulated/0/Download/synthesis-rules/CONTEXT_PACKETS_REGISTRY.md"

# Color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Header
echo -e "${CYAN}"
echo "╔════════════════════════════════════════════════════════════╗"
echo "║         CONTEXT PACKETS REGISTRY - PHASE 1                ║"
echo "╚════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# Extract and display active contexts
echo -e "${GREEN}Active Contexts:${NC}\n"

# Parse registry and display contexts
awk '/^### \[/ {
    # Extract number and title
    match($0, /\[([0-9]+)\]/, num)
    gsub(/^### \[[0-9]+\] /, "")
    title = $0
    number = num[1]

    # Read next lines for status
    getline
    if ($0 ~ /Status:/) {
        status = $0
        gsub(/\*\*Status\*\*: /, "", status)
    }

    # Print formatted entry
    printf "[%s] %s\n", number, title
    printf "    %s\n\n", status

    # Skip to next context
    while (getline && !/^### \[/) {
        if ($0 ~ /\*\*Quick Summary\*\*:/) {
            getline
            summary = $0
            gsub(/^- /, "", summary)
            printf "    📝 %s\n\n", summary
            break
        }
    }
}' "$REGISTRY"

echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"

# Instructions
echo -e "${YELLOW}Commands:${NC}"
echo "  • Load context: Tell Claude 'load context [number]' or 'load context [name]'"
echo "  • Examples:"
echo "    - 'load context 1'"
echo "    - 'load context soccer'"
echo ""

# Statistics
total=$(grep -c "^### \[" "$REGISTRY")
active=$(grep -c "🟢" "$REGISTRY")
in_progress=$(grep -c "🟡" "$REGISTRY")
blocked=$(grep -c "🔴" "$REGISTRY")

echo -e "${BLUE}Statistics:${NC}"
echo "  Total: $total contexts | Active: $active | In Progress: $in_progress | Blocked: $blocked"
echo ""

# Phase 2 preview
if command -v fzf &> /dev/null; then
    echo -e "${GREEN}✅ Phase 2 ready!${NC} fzf installed - interactive menu available"
    echo "   Run: ./context_menu.sh (when Phase 2 implemented)"
else
    echo -e "${YELLOW}⏳ Phase 2 preparing...${NC} Installing fzf for interactive menu"
fi

echo ""
