#!/bin/bash
# 아이맥: 투자 브리프 보관함(비공개 GitHub 저장소)을 옵시디언 iCloud 보관함에 자동으로 받아온다.
#   - 브리프는 '02. Daily Brief', 차트 그림은 '98. Attachments/Daily Brief' 에 들어감(보관함의 다른 노트는 건드리지 않음)
#   - 07:30~09:30, 19:30~21:30 에는 15분마다, 그 밖에는 매시 5분에 받아옴
#   - 잠자기 중 놓친 예약은 깨어날 때 한 번 실행(macOS launchd 기본 동작), 로그인할 때도 1회
#   - git 관리 파일은 iCloud 밖(~/.investment-brief-git)에 두어 iCloud 동기화와 충돌하지 않게 함
#   - 토큰은 macOS 키체인에만 저장(파일에 남기지 않음)
# 사용:  bash setup_obsidian_sync.sh            (설치 / 다시 실행하면 설정을 덮어씀)
#        bash setup_obsidian_sync.sh uninstall  (자동 받아오기 해제, 받은 파일은 그대로 둠)
set -euo pipefail

REPO="${VAULT_REPO:-lsaejinu-star/obsidian-vault}"
GH_USER="${REPO%%/*}"
VAULT_NAME="${VAULT_NAME:-Study For Trillionaire}"
ICLOUD="$HOME/Library/Mobile Documents/iCloud~md~obsidian/Documents"
GD="$HOME/.investment-brief-git"
APP="$HOME/Library/Application Support/investment-brief-sync"
LABEL="com.investment-brief.sync"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/investment-brief-sync.log"
APPLET="$HOME/Applications/BriefSync.app"   # 받아오기를 감싼 전용 앱: 이 앱에만 '전체 디스크 접근 권한'을 줘서 iCloud Drive에 쓰게 함

if [ "${1:-}" = "uninstall" ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  rm -rf "$APPLET"
  echo "자동 받아오기를 해제했습니다. (받은 브리프 파일과 $GD 는 그대로 있습니다)"
  exit 0
fi

echo "== 1/5 Git 확인"
if ! xcode-select -p >/dev/null 2>&1; then
  echo "Git(Xcode 명령어 도구)이 없습니다. 설치 창이 뜨면 [설치]를 누르고, 끝나면 이 스크립트를 다시 실행하세요."
  xcode-select --install || true
  exit 1
fi
git --version

echo "== 2/5 옵시디언 iCloud 보관함 확인"
VAULT="$ICLOUD/$VAULT_NAME"
if [ ! -d "$VAULT" ]; then
  echo "iCloud에 옵시디언 보관함 '$VAULT_NAME' 이(가) 아직 없습니다: $VAULT"
  if [ -d "$ICLOUD" ]; then
    echo "지금 iCloud에 있는 옵시디언 보관함:"; ls -1 "$ICLOUD" | sed 's/^/  - /'
    echo "다른 이름이면:  VAULT_NAME=보관함이름 bash setup_obsidian_sync.sh"
  fi
  echo "보관함이 iCloud에 있어야 아이맥과 iPad가 함께 볼 수 있습니다. 아이맥 Finder의 iCloud Drive > Obsidian 폴더에 보관함이 보이면 다시 실행하세요."
  exit 1
fi
WT="$VAULT"
echo "받아올 위치: $WT"

echo "== 3/5 토큰을 키체인에 저장"
git config --global credential.helper osxkeychain
if printf "protocol=https\nhost=github.com\n\n" | git credential-osxkeychain get 2>/dev/null | grep -q '^password='; then
  echo "키체인에 GitHub 토큰이 이미 있습니다. 새 토큰으로 바꾸려면 Enter 대신 토큰을 붙여넣으세요(그대로 쓰려면 Enter)."
fi
printf "옵시디언 기기용 토큰(github_pat_...)을 붙여넣고 Enter (화면에 보이지 않음): "
read -rs TOKEN; echo
if [ -n "$TOKEN" ]; then
  printf "protocol=https\nhost=github.com\n\n" | git credential-osxkeychain erase 2>/dev/null || true
  printf "protocol=https\nhost=github.com\nusername=%s\npassword=%s\n\n" "$GH_USER" "$TOKEN" | git credential-osxkeychain store
  unset TOKEN
  echo "키체인에 저장했습니다."
fi

echo "== 4/5 보관함 저장소 받아오기"
URL="${VAULT_URL:-https://github.com/$REPO.git}"
mkdir -p "$WT"
if [ ! -d "$GD" ]; then
  git init -q --separate-git-dir="$GD" "$WT"
  rm -f "$WT/.git"
  git --git-dir="$GD" remote add origin "$URL"
fi
git --git-dir="$GD" config core.bare false
git --git-dir="$GD" config core.worktree "$WT"
git --git-dir="$GD" remote set-url origin "$URL"
git --git-dir="$GD" fetch -q origin
BR=$(git --git-dir="$GD" remote show origin 2>/dev/null | sed -n 's/.*HEAD branch: //p'); BR="${BR:-main}"
git --git-dir="$GD" checkout -q -B "$BR" "origin/$BR" 2>/dev/null || git --git-dir="$GD" checkout -q -f -B "$BR" "origin/$BR"
git --git-dir="$GD" branch -q --set-upstream-to="origin/$BR" "$BR"
echo "받은 파일 수: $(git --git-dir="$GD" ls-files | wc -l | tr -d ' ')"

echo "== 5/5 자동 받아오기 예약"
mkdir -p "$APP" "$HOME/Library/LaunchAgents" "$(dirname "$LOG")"
cat > "$APP/pull.sh" <<EOF
#!/bin/bash
# 투자 브리프 보관함 받아오기 (launchd가 실행)
export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin
GD="$GD"
LOG="$LOG"
[ -f "\$LOG" ] && [ \$(wc -l < "\$LOG") -gt 2000 ] && tail -n 500 "\$LOG" > "\$LOG.tmp" && mv "\$LOG.tmp" "\$LOG"
ts=\$(date '+%F %T')
if out=\$(git --git-dir="\$GD" pull -q --ff-only 2>&1); then
  echo "\$ts ok \$(git --git-dir="\$GD" log -1 --format='%cd %s' --date=format:'%m-%d %H:%M')" >> "\$LOG"
else
  echo "\$ts 실패: \$(echo "\$out" | tr '\n' ' ' | cut -c1-300)" >> "\$LOG"
fi
EOF
chmod +x "$APP/pull.sh"

# macOS는 백그라운드 작업이 iCloud Drive에 접근하는 것을 막으므로, 받아오기를 전용 앱으로 감싸 그 앱에만 권한을 준다
mkdir -p "$HOME/Applications"
rm -rf "$APPLET"
osacompile -o "$APPLET" -e "do shell script \"/bin/bash \" & quoted form of \"$APP/pull.sh\""
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$APPLET/Contents/Info.plist" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :LSUIElement true" "$APPLET/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier com.investment-brief.briefsync" "$APPLET/Contents/Info.plist" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string com.investment-brief.briefsync" "$APPLET/Contents/Info.plist"
codesign --force --deep -s - "$APPLET" >/dev/null 2>&1 || true

# 예약 시각: 07:30~09:30 / 19:30~21:30 15분 간격 + 나머지 시각은 매시 5분
times=""
add() { times="$times<dict><key>Hour</key><integer>$1</integer><key>Minute</key><integer>$2</integer></dict>"; }
for h in 0 1 2 3 4 5 6 10 11 12 13 14 15 16 17 18 22 23; do add $h 5; done
for m in 30 45; do add 7 $m; add 19 $m; done
for h in 8 20; do for m in 0 15 30 45; do add $h $m; done; done
for m in 0 15 30; do add 9 $m; add 21 $m; done

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$LABEL</string>
<key>ProgramArguments</key><array><string>$APPLET/Contents/MacOS/applet</string></array>
<key>StartCalendarInterval</key><array>$times</array>
<key>RunAtLoad</key><true/>
<key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 3
echo
echo "설치 완료. 최근 받아오기 기록:"
if tail -n 1 "$LOG" 2>/dev/null | grep -q "Operation not permitted"; then
  echo "(권한이 아직 없어 실패로 나옵니다 — 아래 '전체 디스크 접근 권한'을 켜면 해결됩니다)"
fi
tail -n 3 "$LOG" 2>/dev/null || echo "(아직 기록 없음)"
echo
echo "- 브리프 위치: 옵시디언 '$VAULT_NAME' > 02. Daily Brief (그림은 98. Attachments > Daily Brief)"
echo "- 기록 보기:   tail $LOG"
echo "- 지금 바로 받기: launchctl kickstart gui/$(id -u)/$LABEL"
echo "- 해제:        bash setup_obsidian_sync.sh uninstall"
echo
echo "★ 마지막 한 가지: 시스템 설정 > 개인정보 보호 및 보안 > 전체 디스크 접근 권한 에서"
echo "  [+] 를 누르고 홈 폴더 > 응용 프로그램 > BriefSync 를 추가한 뒤 켜 주세요. (설정 화면을 지금 엽니다)"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles" 2>/dev/null || true
open "$HOME/Applications" 2>/dev/null || true
