#!/data/data/com.termux/files/usr/bin/bash

# Context Packets Management Tool - Interactive fzf Interface
# Usage: ./manage_contexts.sh or manage-contexts (after aliasing)

CONTEXT_DIR="/storage/emulated/0/Download/synthesis-rules"
REGISTRY="$CONTEXT_DIR/CONTEXT_PACKETS_REGISTRY.md"

# Color codes for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Function to extract context entries from registry
extract_contexts() {
    awk '/^### \[/ {
        match($0, /\[([0-9]+)\]/, num)
        gsub(/^### \[[0-9]+\] /, "")
        title = $0
        number = num[1]

        getline
        if ($0 ~ /Status:/) {
            status = $0
            gsub(/\*\*Status\*\*: /, "", status)
        }

        getline
        getline
        getline
        if ($0 ~ /File:/) {
            file = $0
            gsub(/.*`/, "", file)
            gsub(/`.*/, "", file)
        }

        # Format: "number|title|status|file"
        printf "%s|%s|%s|%s\n", number, title, status, file
    }' "$REGISTRY"
}

# Function to get context file path
get_context_file() {
    local number=$1
    grep -A 5 "### \[$number\]" "$REGISTRY" | grep "File:" | sed 's/.*`//;s/`.*//'
}

# Function to show context details
show_context_details() {
    local number=$1
    local file=$(get_context_file "$number")

    if [ -f "$CONTEXT_DIR/$file" ]; then
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "${GREEN}Context #$number Details${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        head -50 "$CONTEXT_DIR/$file"
        echo ""
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "${YELLOW}File: $file${NC}"
        echo -e "${YELLOW}Location: $CONTEXT_DIR/$file${NC}"
    else
        echo -e "${RED}Error: Context file not found: $file${NC}"
    fi
}

# Function to edit context file
edit_context() {
    local number=$1
    local file=$(get_context_file "$number")

    if [ -f "$CONTEXT_DIR/$file" ]; then
        echo -e "${BLUE}Opening $file in vim...${NC}"
        vim "$CONTEXT_DIR/$file"
        echo -e "${GREEN}✅ Context edited${NC}"
    else
        echo -e "${RED}Error: Context file not found: $file${NC}"
    fi
}

# Function to update context status
update_status() {
    local number=$1

    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${YELLOW}Update Status for Context #$number${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    echo "Select new status:"
    echo "  [1] 🟢 Ready to implement"
    echo "  [2] 🟡 In progress"
    echo "  [3] 🔴 Blocked"
    echo "  [4] ✅ Complete"
    echo "  [5] 📋 Planned"
    echo "  [6] 🔮 Vision/Future"
    echo ""
    read -p "Enter choice [1-6]: " choice

    case $choice in
        1) new_status="🟢 Ready to implement" ;;
        2) new_status="🟡 In progress" ;;
        3) new_status="🔴 Blocked" ;;
        4) new_status="✅ Complete" ;;
        5) new_status="📋 Planned" ;;
        6) new_status="🔮 Vision/Future" ;;
        *)
            echo -e "${RED}Invalid choice${NC}"
            return
            ;;
    esac

    echo -e "${GREEN}✅ Status updated to: $new_status${NC}"
    echo -e "${YELLOW}Note: Registry auto-update not yet implemented${NC}"
    echo -e "${YELLOW}Please tell Claude: 'update context $number status to $new_status'${NC}"
}

# Function to archive context
archive_context() {
    local number=$1

    echo -e "${YELLOW}Archive Context #$number${NC}"
    echo ""
    read -p "Are you sure you want to archive this context? [y/N]: " confirm

    if [[ $confirm =~ ^[Yy]$ ]]; then
        echo -e "${GREEN}✅ Context marked for archiving${NC}"
        echo -e "${YELLOW}Please tell Claude: 'archive context $number'${NC}"
    else
        echo -e "${BLUE}Archive cancelled${NC}"
    fi
}

# Function to delete context
delete_context() {
    local number=$1
    local file=$(get_context_file "$number")

    echo -e "${RED}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${RED}⚠️  DELETE Context #$number${NC}"
    echo -e "${RED}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${YELLOW}File: $file${NC}"
    echo ""
    read -p "Are you sure you want to DELETE this context? [y/N]: " confirm

    if [[ $confirm =~ ^[Yy]$ ]]; then
        echo ""
        read -p "Type 'DELETE' to confirm: " confirm2

        if [ "$confirm2" = "DELETE" ]; then
            echo -e "${GREEN}✅ Context marked for deletion${NC}"
            echo -e "${YELLOW}Please tell Claude: 'delete context $number'${NC}"
        else
            echo -e "${BLUE}Deletion cancelled${NC}"
        fi
    else
        echo -e "${BLUE}Deletion cancelled${NC}"
    fi
}

# Function to create new context
create_new_context() {
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${GREEN}Create New Context Packet${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    read -p "Enter topic/title for new context: " topic

    if [ -n "$topic" ]; then
        echo -e "${GREEN}✅ New context requested${NC}"
        echo -e "${YELLOW}Please tell Claude: 'create context packet for $topic'${NC}"
    else
        echo -e "${RED}Error: Topic cannot be empty${NC}"
    fi
}

# Main menu
show_menu() {
    echo -e "${CYAN}"
    echo "╔════════════════════════════════════════════════════════════╗"
    echo "║       CONTEXT MANAGEMENT SYSTEM - fzf Interface           ║"
    echo "╚════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
    echo ""
    echo -e "${GREEN}Keyboard Shortcuts:${NC}"
    echo "  Enter       - View context details"
    echo "  Ctrl+E      - Edit context file (vim)"
    echo "  Ctrl+S      - Update status"
    echo "  Ctrl+A      - Archive context"
    echo "  Ctrl+D      - Delete context"
    echo "  Ctrl+N      - Create new context"
    echo "  ESC         - Exit"
    echo ""
    echo -e "${BLUE}Starting interactive mode...${NC}"
    echo ""
}

# Preview command for fzf
preview_cmd() {
    echo "echo {} | cut -d'|' -f1 | xargs -I{} bash -c '
        file=\$(grep -A 5 \"### \[{}\]\" \"$REGISTRY\" | grep \"File:\" | sed \"s/.*\\\`//;s/\\\`.*//\")
        if [ -f \"$CONTEXT_DIR/\$file\" ]; then
            echo \"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\"
            echo \"📄 File: \$file\"
            echo \"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\"
            echo \"\"
            head -40 \"$CONTEXT_DIR/\$file\"
        fi
    '"
}

# Main interactive loop
main() {
    show_menu

    while true; do
        # Extract contexts
        contexts=$(extract_contexts)

        if [ -z "$contexts" ]; then
            echo -e "${RED}No contexts found in registry${NC}"
            exit 1
        fi

        # fzf selection with keybindings
        selected=$(echo "$contexts" | fzf \
            --delimiter='|' \
            --with-nth=1,2,3 \
            --preview="$(preview_cmd)" \
            --preview-window=right:60%:wrap \
            --height=90% \
            --border \
            --header='Context Management | Enter:View Ctrl+E:Edit Ctrl+S:Status Ctrl+A:Archive Ctrl+D:Delete Ctrl+N:New ESC:Exit' \
            --prompt='Manage > ' \
            --pointer='▶' \
            --color='fg:#ebdbb2,bg:#282828,hl:#fabd2f,fg+:#ebdbb2,bg+:#3c3836,hl+:#fabd2f' \
            --color='info:#83a598,prompt:#bdae93,spinner:#fabd2f,pointer:#fe8019,marker:#fe8019,header:#665c54' \
            --bind 'enter:execute(bash -c "
                number=\$(echo {} | cut -d\"|\" -f1)
                clear
                '$0' --view \$number
                read -p \"Press Enter to continue...\"
            ")+clear-query' \
            --bind 'ctrl-e:execute(bash -c "
                number=\$(echo {} | cut -d\"|\" -f1)
                clear
                '$0' --edit \$number
                read -p \"Press Enter to continue...\"
            ")+clear-query' \
            --bind 'ctrl-s:execute(bash -c "
                number=\$(echo {} | cut -d\"|\" -f1)
                clear
                '$0' --status \$number
                read -p \"Press Enter to continue...\"
            ")+clear-query' \
            --bind 'ctrl-a:execute(bash -c "
                number=\$(echo {} | cut -d\"|\" -f1)
                clear
                '$0' --archive \$number
                read -p \"Press Enter to continue...\"
            ")+clear-query' \
            --bind 'ctrl-d:execute(bash -c "
                number=\$(echo {} | cut -d\"|\" -f1)
                clear
                '$0' --delete \$number
                read -p \"Press Enter to continue...\"
            ")+clear-query' \
            --bind 'ctrl-n:execute(bash -c "
                clear
                '$0' --new
                read -p \"Press Enter to continue...\"
            ")+clear-query'
        )

        # Exit if no selection (ESC pressed)
        if [ -z "$selected" ]; then
            echo ""
            echo -e "${CYAN}Exiting context management system${NC}"
            exit 0
        fi
    done
}

# Handle command-line actions (called from fzf bindings)
case "$1" in
    --view)
        show_context_details "$2"
        ;;
    --edit)
        edit_context "$2"
        ;;
    --status)
        update_status "$2"
        ;;
    --archive)
        archive_context "$2"
        ;;
    --delete)
        delete_context "$2"
        ;;
    --new)
        create_new_context
        ;;
    *)
        main
        ;;
esac
