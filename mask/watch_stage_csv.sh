#!/bin/zsh

log() {
    local timestamp=$(date "+%Y-%m-%d %H:%M:%S")
    echo "[$timestamp] $1"
}

# Configuration
CHECK_INTERVAL=${1:-5}
STAGED_FILES=()
typeset -A SKIP_CACHE

file_contains_error() {
    grep -q "ERROR" "$filepath" 2>/dev/null
}

get_file_state() {
    # Use mtime to detect changes
    stat -c %Y "$1" 2>/dev/null
}

get_changed_csv_files() {
    local changed_files=()

    # Collect unstaged and untracked CSV files
    while IFS= read -r file; do
        changed_files+=("$file")
    done < <(git diff --name-only -- '*.csv' 2>/dev/null || true)

    while IFS= read -r file; do
        changed_files+=("$file")
    done < <(git ls-files --others --exclude-standard -- '*.csv' 2>/dev/null || true)

    # Filter out staged files
    for file in "${STAGED_FILES[@]}"; do
        changed_files=("${changed_files[@]/$file}")
    done

    # Print the resulting list of changed files
    printf '%s\n' "${changed_files[@]}"
}

process_csv_files() {
    local csv_files=$1

    if [[ -z "$csv_files" ]]; then
        return
    fi

    while read -r filepath; do
        # Skip if file doesn't exist
        if [[ ! -f "$filepath" ]]; then
            log "⚠️  File not found: $filepath"
            continue
        fi

        # Check if file contains "ERROR"
        if file_contains_error "$filepath"; then
            local state=$(get_file_state "$filepath")
            if [[ -z "${SKIP_CACHE[$filepath]}" || "${SKIP_CACHE[$filepath]}" != "$state" ]]; then
                log "⏭️  Skipping $filepath (contains ERROR)"
                SKIP_CACHE[$filepath]="$state"
            fi
        else 
            # Stage the file
            if git add "$filepath" 2>/dev/null; then
                log "✅ Staged $filepath"
                STAGED_FILES+=("$filepath")
            else
                log "❌ Failed to stage $filepath"
            fi
        fi
    done < <(echo "$csv_files")
}

main() {
    log "🚀 Starting real-time CSV file watcher..."
    log "📋 Check interval: ${CHECK_INTERVAL} seconds"
    log "⏸️  Press Ctrl+C to stop"
    echo "----------------------------------------"

    trap 'cleanup' INT

    while true; do
        csv_files=$(get_changed_csv_files)
        
        if [[ -n "$csv_files" ]]; then
            process_csv_files "$csv_files"
        fi
        
        sleep "$CHECK_INTERVAL"
    done
}

cleanup() {
    echo "----------------------------------------"
    log "🛑 Watcher stopped by user"
    log "📊 Summary: ${#STAGED_FILES[@]} file(s) staged, ${#SKIP_CACHE[@]} file(s) skipped at least once"
    exit 0
}

main
