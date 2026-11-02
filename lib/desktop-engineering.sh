exec_desktop_tool() {
    local tool="$1"
    shift

    if [[ -n "${DESKTOP_ENGINEERING_DIR:-}" ]]; then
        if [[ -x "$DESKTOP_ENGINEERING_DIR/bin/$tool" ]]; then
            exec "$DESKTOP_ENGINEERING_DIR/bin/$tool" "$@"
        fi
    elif command -v "$tool" >/dev/null 2>&1; then
        exec "$tool" "$@"
    elif [[ -x "$HOME/projects/desktop-engineering/bin/$tool" ]]; then
        exec "$HOME/projects/desktop-engineering/bin/$tool" "$@"
    fi

    echo "Cannot find $tool. Add desktop-engineering/bin to PATH or set" >&2
    echo "DESKTOP_ENGINEERING_DIR to a desktop-engineering checkout containing the shared developer tools." >&2
    return 1
}
