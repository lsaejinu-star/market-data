"""옵시디언 보관함(비공개 GitHub 저장소)에 브리프 마크다운을 올린다.

VAULT_TOKEN : 보관함 저장소 Contents 쓰기 권한만 있는 fine-grained 토큰 (GitHub Secrets)
VAULT_REPO  : 보관함 저장소 (기본 lsaejinu-star/obsidian-vault)
저장 위치    : 저장소 최상단 기준 YYYY/MM/YYYY-MM-DD 아침.md (시험 실행은 _테스트/ 아래)
             아이맥에서는 이 저장소 전체가 옵시디언 보관함의 '투자 브리프' 폴더가 된다.
토큰이 로그에 찍히지 않도록 git 출력은 가려서 남긴다.
"""

import os
import shutil
import subprocess
import tempfile
import time


def enabled():
    return bool(os.environ.get("VAULT_TOKEN"))


def _git(args, cwd, tok):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=180)
    if p.returncode:
        msg = " ".join((p.stderr or p.stdout).split()).replace(tok, "***")[:300]
        raise RuntimeError(f"git {args[0]} 실패: {msg}")
    return p.stdout


def rel_path(until, slot_ko, test):
    name = f"{until:%Y-%m-%d} {slot_ko}.md"
    return f"_테스트/{name}" if test else f"{until:%Y}/{until:%m}/{name}"


def push(md, rel, message):
    tok = os.environ["VAULT_TOKEN"]
    repo = os.environ.get("VAULT_REPO") or "lsaejinu-star/obsidian-vault"
    url = repo if repo.startswith("/") else f"https://x-access-token:{tok}@github.com/{repo}.git"  # 로컬 경로는 시험용
    last = None
    for attempt in range(4):
        d = tempfile.mkdtemp(prefix="vault_")
        try:
            _git(["clone", "-q", "--depth", "1", url, d], None, tok)
            _git(["config", "user.name", "investment-brief-bot"], d, tok)
            _git(["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], d, tok)
            path = os.path.join(d, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fp:
                fp.write(md)
            _git(["add", rel], d, tok)
            if not _git(["status", "--porcelain"], d, tok).strip():
                return f"{repo}:{rel} (변경 없음)"
            _git(["commit", "-q", "-m", message], d, tok)
            _git(["push", "-q", "origin", "HEAD"], d, tok)
            return f"{repo}:{rel}"
        except Exception as e:  # 네트워크 오류·동시 푸시 충돌 → 새로 받아 다시 시도
            last = e
            print(f"[vault] 업로드 재시도 {attempt + 1}/4: {e}", flush=True)
            time.sleep(10 * (attempt + 1))
        finally:
            shutil.rmtree(d, ignore_errors=True)
    raise RuntimeError(f"보관함 업로드 실패: {last}")
