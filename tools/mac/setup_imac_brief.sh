#!/bin/bash
# 아이맥(macOS) + 구글 구독 로그인용 투자 브리프 시험·설치 스크립트
#
#   1) bash tools/mac/setup_imac_brief.sh smoke
#      → 안티그래비티 CLI(agy) 설치·구독 로그인 확인 후, 짧은 글 1건 + 숫자 이미지 1장 작은 시험만 실행
#   2) bash tools/mac/setup_imac_brief.sh test    (인자 없이 실행해도 기본값은 항상 안전한 test!)
#      → 작은 시험 + 맥 키체인 비밀값 점검(파일에 저장 안 함) + TG_TEST=1 전체 시험 브리프를
#        옵시디언 '02. Daily Brief/_테스트/' 폴더에 업로드하고 AGENTS.md 합격 기준 결과를 출력
#      → 운영 중인 GitHub Actions 아침·저녁 Claude 브리프는 전혀 건드리지 않음
#   3) bash tools/mac/setup_imac_brief.sh install
#      → (사용자가 _테스트 브리프를 비교·승인한 뒤에만 실행) 아이맥 06:00·19:00 자동 실행 예약 등록
#   4) bash tools/mac/setup_imac_brief.sh uninstall
#      → 아이맥 자동 실행 예약 해제
set -euo pipefail

MODE="${1:-test}"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
WORK_HOME="$HOME/.investment-brief-runner"
VENV="$WORK_HOME/venv"
MODEL_ENV="$WORK_HOME/models.env"
MEM_FILE="$WORK_HOME/brief_memory.json"
LOG_DIR="$HOME/Library/Logs"
TEST_LOG="$LOG_DIR/investment-brief-test.log"
RUN_LOG="$LOG_DIR/investment-brief-runner.log"
LABEL="com.investment-brief.runner"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
SYNC_LABEL="com.investment-brief.sync"
KC_PREFIX="com.investment-brief"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "이 스크립트는 아이맥(macOS) 전용입니다."
  exit 1
fi

kc_get() {
  security find-generic-password -a "$USER" -s "$KC_PREFIX.$1" -w 2>/dev/null || true
}

kc_set() {
  security add-generic-password -U -a "$USER" -s "$KC_PREFIX.$1" -w "$2" >/dev/null
}

if [ "$MODE" = "uninstall" ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "아이맥 투자 브리프 자동 실행 예약을 해제했습니다."
  exit 0
fi

if [ "$MODE" != "smoke" ] && [ "$MODE" != "test" ] && [ "$MODE" != "install" ] && [ "$MODE" != "run-scheduled" ]; then
  echo "사용법: bash tools/mac/setup_imac_brief.sh [smoke|test|install|uninstall]"
  exit 1
fi

mkdir -p "$WORK_HOME" "$LOG_DIR"
chmod 700 "$WORK_HOME"

setup_env_and_agy() {
  echo "== [1단계] 파이썬 가상환경 및 패키지 준비"
  if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 이 설치되어 있지 않습니다. Xcode 명령어 도구(xcode-select --install) 또는 python.org 설치 후 다시 실행해 주세요."
    exit 1
  fi
  if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV"
  fi
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q -r "$REPO_DIR/requirements-telegram.txt" -r "$REPO_DIR/requirements.txt"
  "$VENV/bin/python" -c "import tgbrief.main"
  echo "  ✓ python -c 'import tgbrief.main' 정상 확인"

  echo
  echo "== [2단계] 안티그래비티 CLI(agy) 및 구글 구독 로그인 확인"
  if ! command -v agy >/dev/null 2>&1; then
    echo "  agy CLI가 없어 공식 설치 스크립트로 설치합니다..."
    curl -fsSL https://antigravity.google/cli/install.sh | bash
  fi
  echo "  ✓ agy 버전: $(agy --version)"

  if ! agy login --status >/dev/null 2>&1; then
    echo "  구글 구독 로그인이 필요합니다. 곧 브라우저가 열리면 구글 계정으로 로그인해 주세요."
    agy login
  fi
  echo "  ✓ 구글 구독 로그인 상태 정상 (별도 API 요금 없음)"

  echo
  echo "== [3단계] 현재 구독 요금제에서 사용 가능한 모델 자동 확인 (agy models)"
  MODELS_OUT="$(agy models 2>/dev/null || true)"
  pick_model() {
    for slug in "$@"; do
      if printf '%s\n' "$MODELS_OUT" | awk '{print $1}' | grep -qx "$slug"; then
        echo "$slug"
        return 0
      fi
    done
    return 1
  }
  M_ANALYSIS="$(pick_model gemini-4-neon-high gemini-4-carbon-high gemini-helium-high gemini-4-hydrogen-high || echo gemini-4-neon-high)"
  M_DIGEST="$(pick_model gemini-4-hydrogen-high gemini-helium-high gemini-4-carbon-medium || echo gemini-4-hydrogen-high)"
  M_AUDIT="$M_ANALYSIS"
  M_SCREEN="$(pick_model gemini-4-hydrogen-medium gemini-helium-medium "$M_DIGEST" || echo gemini-4-hydrogen-medium)"

  cat > "$MODEL_ENV" <<EOF
export TG_ANALYSIS_MODEL="$M_ANALYSIS"
export TG_DIGEST_MODEL="$M_DIGEST"
export TG_AUDIT_MODEL="$M_AUDIT"
export TG_SCREEN_MODEL="$M_SCREEN"
EOF
  chmod 600 "$MODEL_ENV"
  # shellcheck disable=SC1090
  source "$MODEL_ENV"
  echo "  ✓ 작성·검수 모델: $TG_ANALYSIS_MODEL"
  echo "  ✓ 전수 요약 모델: $TG_DIGEST_MODEL"
  echo "  ✓ 리포트 선별 모델: $TG_SCREEN_MODEL"
}

ensure_keychain_secrets() {
  echo
  echo "== [5단계] 맥 키체인 비밀값 확인 (채팅이나 파일에 남기지 않고 macOS 키체인에만 보관)"

  if [ -z "$(kc_get TG_API_ID)" ]; then
    printf "  텔레그램 TG_API_ID (숫자, 입력 내용은 화면에 안 보임): "
    read -rs VAL; echo
    [ -n "$VAL" ] || { echo "TG_API_ID 가 비어 있어 중단합니다."; exit 1; }
    kc_set TG_API_ID "$VAL"
    unset VAL
    echo "  ✓ TG_API_ID 키체인 저장 완료"
  else
    echo "  ✓ TG_API_ID 키체인 확인됨"
  fi

  if [ -z "$(kc_get TG_API_HASH)" ]; then
    printf "  텔레그램 TG_API_HASH (입력 내용은 화면에 안 보임): "
    read -rs VAL; echo
    [ -n "$VAL" ] || { echo "TG_API_HASH 가 비어 있어 중단합니다."; exit 1; }
    kc_set TG_API_HASH "$VAL"
    unset VAL
    echo "  ✓ TG_API_HASH 키체인 저장 완료"
  else
    echo "  ✓ TG_API_HASH 키체인 확인됨"
  fi

  if [ -z "$(kc_get TG_SESSION)" ]; then
    echo
    echo "  ★ 중요: GitHub Actions에서 운영 중인 TG_SESSION을 아이맥과 동시에 쓰면 텔레그램이 세션을 끊을 수 있습니다."
    echo "    아이맥 전용 세션을 새로 만들어 맥 키체인에만 저장합니다(파일은 즉시 자동 삭제)."
    echo "    휴대폰 텔레그램 앱 → 설정 → 기기 → '데스크톱 기기 연결'을 준비해 주세요."
    TMP_LOGIN="$(mktemp -d)"
    trap 'rm -rf "$TMP_LOGIN"' EXIT
    "$VENV/bin/pip" install -q qrcode
    (
      cd "$TMP_LOGIN"
      _REPO="$REPO_DIR" _ID="$(kc_get TG_API_ID)" _HASH="$(kc_get TG_API_HASH)" "$VENV/bin/python" - <<'PY'
import asyncio, os, sys
sys.path.insert(0, os.environ["_REPO"])
import telegram_login
from telethon import TelegramClient
from telethon.sessions import StringSession

async def run():
    api_id = int(os.environ["_ID"].strip())
    api_hash = os.environ["_HASH"].strip()
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    await telegram_login.qr_login(client)
    me = await client.get_me()
    sess = client.session.save()
    await client.disconnect()
    with open("session.out", "w") as fp:
        fp.write(sess)
    print(f"  ✓ 텔레그램 로그인 성공: {me.first_name}")

asyncio.run(run())
PY
    )
    SESS_VAL="$(cat "$TMP_LOGIN/session.out")"
    rm -rf "$TMP_LOGIN"
    kc_set TG_SESSION "$SESS_VAL"
    unset SESS_VAL
    echo "  ✓ 아이맥 전용 TG_SESSION 키체인 저장 완료 (디스크 임시 파일 삭제됨)"
  else
    echo "  ✓ 아이맥 전용 TG_SESSION 키체인 확인됨"
  fi

  if [ -z "$(kc_get VAULT_TOKEN)" ]; then
    # setup_obsidian_sync.sh 에서 저장한 osxkeychain 토큰이 있으면 먼저 안내
    EXISTING_GH="$(printf "protocol=https\nhost=github.com\n\n" | git credential-osxkeychain get 2>/dev/null | sed -n 's/^password=//p' || true)"
    echo "  옵시디언 보관함(obsidian-vault) 업로드용 VAULT_TOKEN 이 필요합니다 (Contents: Read and write 권한)."
    if [ -n "$EXISTING_GH" ]; then
      printf "  키체인의 기존 GitHub 토큰을 그대로 쓰려면 그냥 Enter, 새 VAULT_TOKEN을 넣으려면 붙여넣고 Enter: "
    else
      printf "  VAULT_TOKEN(github_pat_...)을 붙여넣고 Enter (화면에 안 보임): "
    fi
    read -rs VAL; echo
    if [ -z "$VAL" ] && [ -n "$EXISTING_GH" ]; then
      VAL="$EXISTING_GH"
    fi
    unset EXISTING_GH
    [ -n "$VAL" ] || { echo "VAULT_TOKEN 이 비어 있어 중단합니다."; exit 1; }
    kc_set VAULT_TOKEN "$VAL"
    unset VAL
    echo "  ✓ VAULT_TOKEN 키체인 저장 완료"
  else
    echo "  ✓ VAULT_TOKEN 키체인 확인됨"
  fi

  if [ -z "$(kc_get ECOS_API_KEY)" ]; then
    printf "  (선택) 한국은행 ECOS_API_KEY — 없으면 그냥 Enter(글로벌 환율 시세 사용): "
    read -rs VAL; echo
    if [ -n "$VAL" ]; then
      kc_set ECOS_API_KEY "$VAL"
      echo "  ✓ ECOS_API_KEY 키체인 저장 완료"
    fi
    unset VAL
  fi
}

has_quota_limit() {
  local logfile="$1"
  grep -qiE 'RESOURCE_EXHAUSTED|quota|usage limit|rate_limit|rate limit|out of credits|insufficient credits' "$logfile" 2>/dev/null
}

wait_and_probe_agy() {
  # 5시간 구독 한도 초기화를 기다리며 15분 간격(최대 21회 = 5시간 15분)으로 가볍게 확인 후 자동 재개
  local model="${1:-gemini-4-hydrogen-medium}"
  for i in $(seq 1 21); do
    echo "  ⏳ 구독 사용량 한도 초기화 대기 중... 15분 뒤 자동 확인 ($i/21)"
    sleep 900
    if out="$(printf 'OK' | agy --no-server --disable-slash-commands --sandbox --model "$model" --output-format json --print-timeout 60s --settings '{"useG1Credits":false,"permissions":{"allow":[],"deny":["read_file(*)","command(*)","write_file(*)","read_url(*)","execute_url(*)","mcp(*)"]}}' 2>&1)"; then
      cid="$(printf '%s' "$out" | sed -n 's/.*"conversation_id":"\([^"]*\)".*/\1/p')"
      [ -n "$cid" ] && agy conversations clean --yes "$cid" >/dev/null 2>&1 || true
      echo "  ✓ 구독 사용량 한도가 풀렸습니다! 자동으로 본 실행을 시작합니다."
      return 0
    fi
  done
  echo "  ⚠️ 5시간 15분 대기 후에도 사용량 한도가 풀리지 않았습니다."
  return 1
}

run_smoke_step() {
  echo
  echo "== [4단계] 작은 시험: 짧은 글 1건 + 숫자 표 이미지 1장 판독 (tgbrief.smoke_test)"
  local tmp_smoke
  tmp_smoke="$(mktemp)"
  chmod 600 "$tmp_smoke"
  # shellcheck disable=SC1090
  [ -f "$MODEL_ENV" ] && source "$MODEL_ENV"
  if ! (cd "$REPO_DIR" && TG_LLM_BACKEND=agy "$VENV/bin/python" -m tgbrief.smoke_test 2>&1 | tee "$tmp_smoke"); then
    if has_quota_limit "$tmp_smoke"; then
      rm -f "$tmp_smoke"
      wait_and_probe_agy "${TG_DIGEST_MODEL:-gemini-4-hydrogen-high}"
      (cd "$REPO_DIR" && TG_LLM_BACKEND=agy "$VENV/bin/python" -m tgbrief.smoke_test)
      return 0
    fi
    rm -f "$tmp_smoke"
    exit 1
  fi
  rm -f "$tmp_smoke"
}

if [ "$MODE" = "smoke" ]; then
  setup_env_and_agy
  run_smoke_step
  exit 0
fi

if [ "$MODE" = "test" ]; then
  setup_env_and_agy
  run_smoke_step
  ensure_keychain_secrets

  echo
  echo "== [6단계] 시험 모드(TG_TEST=1) 전체 투자 브리프 실행"
  echo "  - 현재 돌아가는 아침·저녁 Claude 브리프는 그대로 유지됩니다."
  echo "  - 텔레그램 읽음 처리·기억 덮어쓰기를 하지 않고 '02. Daily Brief/_테스트/' 폴더에만 올립니다."
  echo "  - 실행 도중 구독 사용량 한도에 걸리면 한도가 풀릴 때 자동으로 다시 실행합니다."

  run_test_once() {
    rm -f "$TEST_LOG"
    touch "$TEST_LOG"
    chmod 600 "$TEST_LOG"
    START_TS="$(date +%s)"
    (
      cd "$REPO_DIR"
      # shellcheck disable=SC1090
      source "$MODEL_ENV"
      export TG_LLM_BACKEND="agy"
      export TG_TEST="1"
      export TG_PHASE="final"
      export TG_API_ID="$(kc_get TG_API_ID)"
      export TG_API_HASH="$(kc_get TG_API_HASH)"
      export TG_SESSION="$(kc_get TG_SESSION)"
      export VAULT_TOKEN="$(kc_get VAULT_TOKEN)"
      export ECOS_API_KEY="$(kc_get ECOS_API_KEY)"
      "$VENV/bin/python" -m tgbrief.main 2>&1 | tee "$TEST_LOG"
    )
    END_TS="$(date +%s)"
  }

  run_test_once
  if grep -q '사용 불가 → 간이 브리프로 전환' "$TEST_LOG" && has_quota_limit "$TEST_LOG"; then
    # shellcheck disable=SC1090
    source "$MODEL_ENV"
    if wait_and_probe_agy "${TG_ANALYSIS_MODEL:-gemini-4-neon-high}"; then
      run_test_once
    fi
  fi

  ELAPSED_SEC=$((END_TS - START_TS))
  ELAPSED_MIN=$((ELAPSED_SEC / 60))
  ELAPSED_REM=$((ELAPSED_SEC % 60))

  # 아이맥 자동 동기화(BriefSync)가 설치되어 있으면 즉시 iCloud 옵시디언 폴더로 당겨온다
  launchctl kickstart "gui/$(id -u)/$SYNC_LABEL" >/dev/null 2>&1 || true

  echo
  echo "=================================================================="
  echo "  AGENTS.md 합격 기준 자동 점검 결과 (TG_TEST=1)"
  echo "=================================================================="
  DIGEST_LINE="$(grep -E '\[brief\] 전수 요약:' "$TEST_LOG" | tail -n 1 || true)"
  AUDIT_LINE="$(grep -E '원문 대조 [0-9]+건' "$TEST_LOG" | tail -n 1 || true)"
  UPLOAD_LINE="$(grep -E '옵시디언 보관함 업로드 완료:' "$TEST_LOG" | tail -n 1 || true)"
  USAGE_LINE="$(grep -E '사용량\(구독, 이번 단계\):' "$TEST_LOG" | tail -n 1 || true)"

  echo "  1. 모듈 불러오기(import tgbrief.main): 통과"
  echo "  2. 작은 시험(글 1건 + 숫자 이미지 1장): 통과"
  echo "  3. 전수 요약(N/N건): ${DIGEST_LINE:-확인 필요}"
  echo "  4. 원문 대조 검수: ${AUDIT_LINE:-확인 필요}"
  if [ "$ELAPSED_SEC" -le 1500 ]; then
    echo "  5. 소요 시간(25분 이내 기준): ${ELAPSED_MIN}분 ${ELAPSED_REM}초 (통과)"
  else
    echo "  5. 소요 시간(25분 이내 기준): ${ELAPSED_MIN}분 ${ELAPSED_REM}초 (25분 초과 — 모델 조정 필요)"
  fi
  echo "  6. 업로드 위치: ${UPLOAD_LINE:-업로드 로그 없음}"
  echo "  7. 토큰 및 예상 요금: ${USAGE_LINE:-사용량 로그 없음}"
  echo "     → 구글 구독 로그인 방식이므로 실제 추가 청구 요금은 0원입니다."
  echo "=================================================================="
  echo "옵시디언 보관함의 '02. Daily Brief > _테스트' 폴더에서 기존 브리프와 나란히 비교해 보세요."
  exit 0
fi

if [ "$MODE" = "run-scheduled" ]; then
  # launchd 가 06:00·19:00 KST 에 호출하는 실제 운영 실행 (한도 초과 시 풀리면 자동 재실행)
  [ -f "$RUN_LOG" ] && [ "$(wc -l < "$RUN_LOG")" -gt 3000 ] && tail -n 800 "$RUN_LOG" > "$RUN_LOG.tmp" && mv "$RUN_LOG.tmp" "$RUN_LOG"
  touch "$RUN_LOG"
  chmod 600 "$RUN_LOG"
  cd "$REPO_DIR"
  # shellcheck disable=SC1090
  [ -f "$MODEL_ENV" ] && source "$MODEL_ENV"
  HOUR=$((10#$(TZ=Asia/Seoul date +%H)))
  if [ "$HOUR" -lt 13 ]; then SLOT="morning"; else SLOT="evening"; fi
  export TG_LLM_BACKEND="agy"
  export TG_TEST="0"
  export TG_PHASE="final"
  export TG_SLOT="$SLOT"
  export TG_MEMORY="$MEM_FILE"
  export TG_MEMORY_OUT="$MEM_FILE.new"
  export TG_API_ID="$(kc_get TG_API_ID)"
  export TG_API_HASH="$(kc_get TG_API_HASH)"
  export TG_SESSION="$(kc_get TG_SESSION)"
  export VAULT_TOKEN="$(kc_get VAULT_TOKEN)"
  export ECOS_API_KEY="$(kc_get ECOS_API_KEY)"

  STEP_LOG="$(mktemp)"
  chmod 600 "$STEP_LOG"
  trap 'rm -f "$STEP_LOG"' EXIT
  if "$VENV/bin/python" -m tgbrief.main > "$STEP_LOG" 2>&1; then
    cat "$STEP_LOG" >> "$RUN_LOG"
    if grep -q '사용 불가 → 간이 브리프로 전환' "$STEP_LOG" && has_quota_limit "$STEP_LOG"; then
      if wait_and_probe_agy "${TG_ANALYSIS_MODEL:-gemini-4-neon-high}" >> "$RUN_LOG" 2>&1; then
        "$VENV/bin/python" -m tgbrief.main >> "$RUN_LOG" 2>&1
      fi
    fi
    if [ -f "$MEM_FILE.new" ]; then
      mv "$MEM_FILE.new" "$MEM_FILE"
      chmod 600 "$MEM_FILE"
    fi
    launchctl kickstart "gui/$(id -u)/$SYNC_LABEL" >/dev/null 2>&1 || true
  else
    cat "$STEP_LOG" >> "$RUN_LOG"
    exit 1
  fi
  exit 0
fi

if [ "$MODE" = "install" ]; then
  setup_env_and_agy
  ensure_keychain_secrets
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$REPO_DIR/tools/mac/setup_imac_brief.sh</string>
    <string>run-scheduled</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>19</integer><key>Minute</key><integer>0</integer></dict>
  </array>
  <key>StandardOutPath</key><string>$RUN_LOG</string>
  <key>StandardErrorPath</key><string>$RUN_LOG</string>
</dict></plist>
EOF
  plutil -lint "$PLIST" >/dev/null
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo
  echo "아이맥 자동 실행 예약(매일 06:00·19:00)이 등록되었습니다."
  echo "  - 아이맥이 잠자기에 들어가도 제시간에 깨어나도록 아래 명령을 한 번 실행해 주세요:"
  echo "      sudo pmset repeat wakeorpoweron MTWRFSU 05:55:00"
  echo "    (저녁 19:00에도 잠자기 상태라면 시스템 설정 > 에너지 절약에서 잠자기 시간을 조절하거나 깨어 있게 설정해 주세요.)"
  echo "  - 중복 실행을 막기 위해 GitHub Actions의 기존 타이머(brief-timer.yml, telegram-report.yml, telegram-prep.yml)는 반드시 함께 꺼야 합니다."
fi
