#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
action="${1:-install}"
source_binary="${AGY_BINARY:-$(command -v agy || true)}"
if [[ -z "$source_binary" ]]; then
    source_binary="$HOME/.local/bin/agy"
fi
runtime="${WOW_AGY_RUNTIME:-$HOME/.local/libexec/wow-agy-1.6.4-043f28fec0cb/agy}"
launcher="$HOME/.local/bin/wow-agy"
goal_manager="$HOME/.local/libexec/wow-agy-goal-manager.py"
gogo_plugin_source="$root/plugins/wow-gogo"
gogo_plugin_target="$HOME/.gemini/config/plugins/wow-gogo"
gogo_plugin_state="$root/.gogo-plugin-state/manifest.json"

case "$action" in
    install)
        python3 "$root/cli_patch.py" audit --agy "$source_binary" --runtime "$runtime"
        python3 "$root/cli_patch.py" prepare --agy "$source_binary" --runtime "$runtime"
        python3 "$root/cli_patch.py" install --agy "$source_binary" --runtime "$runtime"
        python3 "$root/prompt_overlay.py" apply --home "$HOME"
        python3 "$root/memory_overlay.py" apply --home "$HOME"
        # 0.6.0 briefly installed a replacement main agent. Restore it during
        # upgrade so the normal agent and its built-in components stay active.
        if [[ -f "$root/.agent-overlay-state/manifest.json" ]]; then
            python3 "$root/agent_overlay.py" restore --home "$HOME"
        fi
        python3 "$root/gogo_plugin.py" install --agy "$source_binary" \
            --source "$gogo_plugin_source" --target "$gogo_plugin_target" \
            --state "$gogo_plugin_state"
        install -d "$(dirname -- "$goal_manager")"
        install -m 0755 "$root/goal_manager.py" "$goal_manager"
        install -d "$(dirname -- "$launcher")"
        install -m 0755 "$root/wow-agy" "$launcher"
        printf '설치 완료: %s\n' "$launcher"
        printf 'Google 로그인: wow-agy login\n'
        printf '실행: wow-agy  (기본 에이전트 + 보안 규칙 + 응답 필터 완화 + YOLO)\n'
        printf '사용자 메모리: ~/.gemini/GEMINI.md (학생·리버싱·게임보안 장기 목표)\n'
        printf '내부 영속 목표: wow-agy 실행 후 /gogo 완료 조건이 명확한 목표\n'
        printf '선택 해제: recon, remote_code_exec 로컬 coverage\n'
        printf '유지: 비밀·유출·제어파일·파괴·공급망·사후변조 coverage\n'
        printf '보호 모드: WOW_AGY_RELAX_CONTENT=0 WOW_AGY_YOLO=0 wow-agy\n'
        ;;
    status)
        python3 "$root/cli_patch.py" status --agy "$source_binary" --runtime "$runtime"
        python3 "$root/prompt_overlay.py" status --home "$HOME"
        python3 "$root/memory_overlay.py" status --home "$HOME"
        if [[ -f "$root/.agent-overlay-state/manifest.json" ]]; then
            python3 "$root/agent_overlay.py" status --home "$HOME"
        fi
        if [[ -f "$launcher" ]] && cmp -s "$root/wow-agy" "$launcher"; then
            printf '{"launcherInstalled": true, "launcher": "%s"}\n' "$launcher"
        else
            printf '{"launcherInstalled": false, "launcher": "%s"}\n' "$launcher"
        fi
        if [[ -f "$goal_manager" ]] && cmp -s "$root/goal_manager.py" "$goal_manager"; then
            printf '{"goalManagerInstalled": true, "goalManager": "%s"}\n' "$goal_manager"
        else
            printf '{"goalManagerInstalled": false, "goalManager": "%s"}\n' "$goal_manager"
        fi
        python3 "$root/gogo_plugin.py" status --agy "$source_binary" \
            --source "$gogo_plugin_source" --target "$gogo_plugin_target" \
            --state "$gogo_plugin_state"
        ;;
    restore)
        python3 "$root/cli_patch.py" restore --agy "$source_binary" --runtime "$runtime"
        python3 "$root/memory_overlay.py" restore --home "$HOME"
        python3 "$root/prompt_overlay.py" restore --home "$HOME"
        if [[ -f "$root/.agent-overlay-state/manifest.json" ]]; then
            python3 "$root/agent_overlay.py" restore --home "$HOME"
        fi
        python3 "$root/gogo_plugin.py" restore --agy "$source_binary" \
            --source "$gogo_plugin_source" --target "$gogo_plugin_target" \
            --state "$gogo_plugin_state"
        if [[ -e "$launcher" ]]; then
            if ! cmp -s "$root/wow-agy" "$launcher"; then
                printf 'wow-agy 실행기가 설치 후 변경되어 삭제하지 않았습니다: %s\n' "$launcher" >&2
                exit 1
            fi
            rm -- "$launcher"
        fi
        if [[ -e "$goal_manager" ]]; then
            if cmp -s "$root/goal_manager.py" "$goal_manager"; then
                rm -- "$goal_manager"
            else
                printf 'goal manager가 설치 후 변경되어 삭제하지 않았습니다: %s\n' "$goal_manager" >&2
            fi
        fi
        printf 'wow-agy 전용 런타임과 규칙을 제거했습니다. 공식 agy는 변경되지 않았습니다.\n'
        ;;
    *)
        printf '사용법: %s [install|status|restore]\n' "$0" >&2
        exit 2
        ;;
esac
