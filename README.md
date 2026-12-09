# market-data

매일 미국장 마감 후 GitHub Actions가 데이터를 모아 `data/` 폴더에 저장합니다.
매크로 브리핑 예약 작업이 이 파일들을 읽어 대시보드에 씁니다.

| 파일 | 내용 | 스크립트 |
|---|---|---|
| `data/market_latest.json` | 미국 지수·SOX·VIX, 환율·DXY, 원자재 선물, 코스피·해외지수, 섹터 ETF, 매그니피센트7·노키아, YTD용 ETF, 코인 | `fetch_market.py` |
| `data/macro_latest.json` | FRED: CPI·PCE·PPI(전월비·전년비), 실업률, 비농업고용, 실업수당청구, EFFR, 국채금리, 10-2 스프레드, HY 스프레드 | `fetch_macro.py` |
| `data/breadth_latest.json` | S&P500 기준 시장폭: 상승/하락 종목 수, 52주 신고가/신저가, 50·200일선 위 비율, 상승·하락 상위 10 | `fetch_breadth.py` |
| `data/telegram/<채널>.json` | 텔레그램 공개 채널 최근 26시간 게시물(정확한 게시 시각 포함) | `fetch_telegram.py` |
| `data/news_latest.json` | 국채 입찰 결과·예정(TreasuryDirect), 연준·ECB·BOE·BOJ·한국은행 공식 RSS, 보유주식(GOOGL·NOK) 뉴스 헤드라인 | `fetch_news.py` |
| `data/krw_official.json` | 원/달러 매매기준율(한국은행 ECOS). Secrets에 `ECOS_API_KEY`가 있어야 동작 | `fetch_ecos.py` |
| `data/history_ytd.json` | 대시보드 YTD 차트용 약 14개월 시계열(매일 전체 재생성) | `fetch_history.py` |

시세 파일의 `theme_etfs` 그룹에는 하위 테마 ETF(SMH·IGV·XBI·KRE·ITA·URA·GRID·PAVE)가 들어 있습니다.

- 실행 시각: 평일 UTC 20:20, 21:15 (한국 05:20, 06:15)
- 각 수집은 독립적으로 돌아서 하나가 실패해도 나머지는 저장됩니다.
- 수동 실행: Actions 탭 → market-data → Run workflow

이 저장소에는 API 키나 개인정보를 넣지 마세요.

## 텔레그램 데일리 투자 브리프 (`telegram-report` 워크플로, `tgbrief/`)

하루 두 번 메일을 보냅니다. **아침 07:30**(전날 19:00~당일 07:00 글, 03:00에 1단계로 미리 요약 → Claude 구독 5시간 한도가 08:00에 초기화)과 **저녁 19:30**(당일 07:00~19:00 글). 구성은 텔레그램 투자 아이디어 + 리포트 갤러리(미장) + 아침에만 파이썬으로 만든 시장 수치표·일정(AI 해설 없음)이며, 직전 브리프에서 다룬 주제는 새 전개가 없으면 생략합니다. 정시 실행은 `brief-timer.yml`(릴레이 타이머)이 맡고 예약 실행은 백업입니다. 실패하면 알림 메일이 가고, 앞선 실행이 실패했거나 아침 07:30 이후 시작되면 Claude 없이 간이 브리프를 보냅니다. Actions 수동 실행은 기본이 시험 모드입니다.

1. 본인 텔레그램 계정으로 구독 채널 글·이미지와 리포트 갤러리 이미지를 수집
2. **전수 요약**: 모든 글(본문이 이미지인 글은 이미지까지)을 한 줄씩 요약·분류해 누락을 막음
3. 투자 아이디어 브리프 작성(상세 해설·계산·So what, 등락/구성비 **차트** 포함). 본문에 쓰이지 않은 글은 '그 밖에 알아둘 소식' 슬라이드에 모두 정리
4. 리포트 갤러리 중 미국 증시 관련 리포트만 골라 상세 분석
5. 슬라이드형 HTML 메일 발송(본문 + .html 첨부) 후, **수집 구간까지의 글을 텔레그램에서 읽음 처리**

Actions 탭 → telegram-report → *Run workflow*로 수동 실행도 됩니다.

> 공개 저장소이므로 수집 원문·이미지·결과물은 커밋하지 않으며, 로그에는 건수와 사용량만 남깁니다.

### 처음 한 번 설정 (GitHub → Settings → Secrets and variables → Actions)

| Secret | 값 | 얻는 법 |
|---|---|---|
| `TG_API_ID`, `TG_API_HASH` | 텔레그램 API 키 | https://my.telegram.org → API development tools |
| `TG_SESSION` | 로그인 세션 문자열 | PC 또는 Codespace 터미널에서 `pip install telethon qrcode` 후 `python telegram_login.py` → 휴대폰 텔레그램(설정 → 기기 → 데스크톱 기기 연결)으로 QR 스캔 |
| `CLAUDE_CODE_OAUTH_TOKEN` | Claude 구독 토큰(1년 유효, Pro/Max 등 구독 필요) | 본인 PC에 Claude Code 설치 후 `claude setup-token` → 브라우저 승인 → 출력된 토큰 |
| `GMAIL_USER` | 보내는 Gmail 주소 | 예: 본인 Gmail |
| `GMAIL_APP_PASSWORD` | Gmail 앱 비밀번호 16자리 | Google 계정 → 보안 → 2단계 인증 켠 뒤 → 앱 비밀번호 |
| `MAIL_TO` | 받는 주소(쉼표로 여러 개) | 예: `lsaejinu@naver.com` |

선택(Variables 탭): `TG_CHANNELS`(기본 `auto` = 텔레그램 대화 목록의 모든 구독 채널, 비공개 채널 포함, 사기 표시 채널 제외), `TG_EXCLUDE`(빼고 싶은 채널 아이디·이름, 쉼표 구분), `TG_REPORT_CHANNEL`(기본 `report_figure_by_offset`), `TG_MAX_REPORTS`(하루 분석 리포트 상한, 기본 25). 발송·수집 시각과 읽음 처리는 워크플로의 `TG_SEND_AT`, `TG_WINDOW_START`, `TG_WINDOW_END`, `TG_MARK_READ`(1=읽음 처리)로 바꿀 수 있습니다.

### 주의
- `TG_SESSION`은 계정 전체 접근 권한입니다. Secrets 외의 곳에 남기지 마세요. 유출이 의심되면 텔레그램 → 설정 → 기기에서 세션을 종료하세요.
- 분석은 Claude Code CLI를 **구독 토큰**으로 실행하므로 API 요금은 따로 들지 않지만, **구독 사용량 한도를 함께 씁니다**. 미장 여부 선별은 `claude-haiku-5-5`, 분석은 `claude-opus-5-5`(`TG_SCREEN_MODEL`, `TG_ANALYSIS_MODEL`로 변경 가능)이며, 하루 분석 리포트 수는 `TG_MAX_REPORTS`로 제한합니다. 실행 로그 끝에 토큰 사용량이 찍힙니다.
- `CLAUDE_CODE_OAUTH_TOKEN`도 계정 권한이 있는 비밀값입니다. 1년 후 만료되면 `claude setup-token`으로 다시 발급해 교체하세요.

## 주담대 금리 월간 리포트 (`mortgage-monitor` 워크플로, `mortgage/`)

2028년 2월 주담대 심사에 대비해 **매달 1일 07:13(한국 시간)** 리포트 메일을 보냅니다. 2028년 3월이 지나면 실행을 건너뛰니 그때 워크플로를 끄면 됩니다.

1. 한국은행 ECOS에서 기준금리, 국고채 3·5년, 예금은행 가계대출·주담대 신규취급 금리를 받습니다(`mortgage/ecos.py`). 통계 항목은 이름으로 찾고, 못 찾으면 "미확인"으로 남깁니다(COFIX·은행채 5년물은 ECOS에 없을 수 있음).
2. 스트레스 금리와 예시 차주(연소득 5,000만 원, 30년, 변동형)의 DSR 한도를 계산합니다(`mortgage/calc.py`, 정책 값은 `mortgage/policy.json`).
3. Claude가 공식 기관 사이트만 참고해 실제 데이터, 2028년 2월 시나리오 3개, 다음 달 일정을 정리합니다. 언론 기사와 Bigdata.com은 쓰지 않습니다.
4. 메일 발송 후 수치와 전망을 `data/mortgage_history.csv`에 한 줄 추가합니다. 다음 달 실행 때 이 기록을 읽어 전월과 비교합니다.

- 필요한 Secrets: 텔레그램 브리프와 같은 `ECOS_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `MAIL_TO`(추가 설정 없음)
- 수동 실행: Actions 탭 → mortgage-monitor → Run workflow (기본은 시험 모드: 제목에 [시험], 기록에 쓰지 않음)
- 6월·12월 스트레스 DSR 발표가 나오면 `mortgage/policy.json`만 고칩니다.
- 공개 저장소이므로 실제 소득·대출 잔액 같은 개인 정보는 넣지 않습니다(예시 값만 사용).
- 로컬 확인: `MG_DRY=1 python -m mortgage.main` (Claude·메일 없이 수집·계산 결과만 출력)
