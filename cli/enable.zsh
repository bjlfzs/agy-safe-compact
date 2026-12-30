# Keep scripts, redirected commands, and nested terminals on the original binary.
if (( ! $+aliases[agy] && ! $+functions[agy] )); then
  function agy {
    if [[ -t 0 && -t 1 && -z ${AGY_HANDOFF_OFF:-} && -z ${AGY_SMART_COMPACT_RUN:-} &&
          -z ${AGY_INTENT_KEEPER_RUN:-} && -z ${AGY_INTERACTIVE_HANDOFF_B:-} &&
          -f "$HOME/.gemini/config/hooks/agy-smart-compact-cli/interactive.py" &&
          "$(whence -p agy)" == "$HOME/.local/bin/agy" ]]; then
      /usr/bin/python3 -I -B -S "$HOME/.gemini/config/hooks/agy-smart-compact-cli/interactive.py" "$@"
    else
      command agy "$@"
    fi
  }
fi
