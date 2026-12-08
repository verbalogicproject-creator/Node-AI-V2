#!/data/data/com.termux/files/usr/bin/bash

# Context Menu - Interactive Context Browser
# Uses fzf for fuzzy searching and arrow key navigation
# Created: December 4, 2025

CONTEXTS_DIR="/storage/emulated/0/Download/synthesis-rules/contexts"

# Check if fzf is installed
if ! command -v fzf &> /dev/null; then
    echo "❌ fzf not installed. Install with: pkg install fzf"
    exit 1
fi

# Check if contexts directory exists
if [ ! -d "$CONTEXTS_DIR" ]; then
    echo "❌ Contexts directory not found: $CONTEXTS_DIR"
    exit 1
fi

# Get list of context files (exclude README)
cd "$CONTEXTS_DIR" || exit 1
contexts=$(find . -maxdepth 1 -name "*.md" ! -name "README.md" -type f | sed 's|^\./||' | sort)

if [ -z "$contexts" ]; then
    echo "❌ No context files found in $CONTEXTS_DIR"
    exit 1
fi

# Preview command - show first 50 lines of selected context
preview_cmd="head -50 $CONTEXTS_DIR/{}"

# Run fzf with preview
selected=$(echo "$contexts" | fzf \
    --height=80% \
    --layout=reverse \
    --border=rounded \
    --prompt="📁 Select Context > " \
    --header="⬆️⬇️ Navigate | Type to filter | Enter to open | Esc to cancel" \
    --preview="$preview_cmd" \
    --preview-window=right:60%:wrap \
    --color='fg:#ebdbb2,bg:#282828,hl:#fabd2f,fg+:#ebdbb2,bg+:#3c3836,hl+:#fabd2f' \
    --color='info:#83a598,prompt:#fb4934,pointer:#fe8019,marker:#8ec07c,spinner:#fabd2f')

# If selection was made, display the file
if [ -n "$selected" ]; then
    clear
    echo "📄 Context: $selected"
    echo "─────────────────────────────────────"
    echo
    cat "$CONTEXTS_DIR/$selected"
    echo
    echo "─────────────────────────────────────"
    echo "💡 Tip: You can now reference this context in your work!"
    echo "📂 File: $CONTEXTS_DIR/$selected"
else
    echo "❌ No context selected"
    exit 1
fi
