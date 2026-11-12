# dreamnote-agents

개인 테스트용 개발팀 자동화 모음.

- **PR Notify** (주력): 내 PR에 리뷰어가 지정되면 PR을 요약해 리뷰어를 멘션하며 Slack에 올린다.
  그 PR이 머지(또는 머지 없이 종료)되면 같은 스레드에 나를 멘션해 알린다.
- **PR Digest**: 여러 레포의 최근 PR을 한 번에 요약한다. 스케줄은 꺼 두었고 수동 실행만 가능.

## 구조

```
.github/workflows/pr-notify.yml   # workflow_dispatch 전용 (아래 launchd가 실행) + 수동 실행
.github/workflows/pr-digest.yml   # 수동 실행
ops/pr-notify-trigger.sh          # 평일 13:00~19:00 KST에만 PR Notify를 실행 요청
ops/com.dreamnote.pr-notify-trigger.plist  # 맥 launchd: 매시 0·30분에 위 스크립트 실행
scripts/pr_notify.py              # 새 리뷰 요청 감지 → PR 1건 요약 → 리뷰어 멘션 Slack 게시
scripts/pr_digest.py              # 여러 레포 PR 수집 → 다이제스트
scripts/common.py                 # gh / Claude API / Slack / Actions 요약 공용 헬퍼
```

PR 이벤트는 그 PR이 있는 레포의 워크플로에만 전달되므로, 회사 레포를 건드리지 않도록
이 레포에서 30분마다 `WATCH_REPOS`의 열린 PR을 조회해 새 리뷰 요청을 찾는다 (알림까지 최대 30~35분 지연).
시간대 밖(평일 13시 전·19시 이후, 주말)에 생긴 요청은 다음 실행에서 알린다.

실행은 GitHub Actions 스케줄 대신 맥 launchd가 깨운다. Actions 스케줄은 실행이 적은 레포에서 몇 시간씩 밀리거나
건너뛰어(이틀간 예정 50여 회 중 6회, 새벽 1~2시 실행) 쓰지 않는다.
- 설치: `cp ops/com.dreamnote.pr-notify-trigger.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.dreamnote.pr-notify-trigger.plist`
- 해제: `launchctl bootout gui/$(id -u)/com.dreamnote.pr-notify-trigger`
- 로그: `~/Library/Logs/dreamnote-agent/pr-notify-trigger.log`
- 맥이 꺼져 있거나 잠자는 동안은 실행되지 않는다. 깨어나면 launchd가 놓친 실행을 한 번 몰아서 돌리고,
  감지 범위(72시간) 안의 요청은 그때 알린다.

- 감지 기준: `PR_AUTHOR`가 작성한 열린 PR에서 최근 `LOOKBACK_MINUTES` 안에 생긴 리뷰 요청.
  워크플로에서 4320분(72시간)으로 지정해 금 19시 → 월 13시 공백도 덮는다 (스크립트 기본값은 120분).
  지정 후 취소된 요청은 무시하고, 재요청은 새 알림으로 처리한다.
- 중복 방지: 알린 요청은 `notify-state` 브랜치의 `notified.json`에 기록 (14일 보관).
- 머지 알림: 알림 메시지 위치를 `threads.json`에 남겨 두고, 매 실행마다 그 PR이 닫혔는지 확인해
  처음 알림 스레드에 `PR_AUTHOR`를 멘션하는 답글을 단다. 30일 넘게 열려 있는 PR은 감시를 멈춘다.
  수동 실행(`force_pr`) 알림은 기록하지 않으므로 대상이 아니다.
- 노션 작업 보고: 머지된 PR 본문의 `노션 일감: <링크>` 줄로 일감 페이지를 찾아 맨 아래에 덧붙인다
  (체크박스 브리핑 — 한 일 ☑ / 후속 ☐ → 💡 핵심 정리, `코드`·**굵게**·링크 서식 적용).
  `NOTION_TASK_DB` 소속 페이지에만 쓰고, 결과는 머지 알림 스레드에 한 줄로 남긴다.
  `노션 일감: 없음`이면 조용히 건너뛰고, 줄이 없으면 스레드에 "건너뜀"을 남긴다.
  테스트: Run workflow → `report_pr=owner/repo#번호`, `notion_page=<일감 링크>` (머지 여부 무관)
- 요약: `gh`로 PR 정보·파일 목록·diff(최대 12,000자)를 모아 Claude API를 PR당 **한 번** 호출한다.
  에이전트에게 도구 권한을 주지 않으므로 비용·위험이 작다.
- 조회 권한이 없는 레포는 0건으로 넘기지 않고 실행을 실패로 표시한다.

## 설정 (Settings → Secrets and variables → Actions)

| 종류 | 이름 | 값 |
| --- | --- | --- |
| Secret | `ANTHROPIC_API_KEY` | 개인 Anthropic API 키 |
| Secret | `ORG_READ_TOKEN` | TrueValuekr 대상 fine-grained 토큰 (Pull requests/Contents: Read) |
| Secret | `SLACK_BOT_TOKEN` | Slack 앱 승인 후 `xoxb-...` (`chat:write`) |
| Secret | `NOTION_TOKEN` | 노션 내부 연동 토큰 (`ntn_...`). 일감 DB에 연결돼 있어야 함 |
| Variable | `NOTION_TASK_DB` | 보고를 쓸 수 있는 일감 DB ID (그 외 페이지에는 쓰지 않음) |
| Variable | `WATCH_REPOS` | 감시할 레포 (공백 구분) |
| Variable | `PR_AUTHOR` | 감시할 PR 작성자 GitHub 아이디 |
| Variable | `SLACK_CHANNEL_ID` | `C0...` (봇을 채널에 초대해 둘 것) |
| Variable | `SLACK_USER_MAP` | `{"github아이디": "U0..."}` 리뷰어와 `PR_AUTHOR` 모두. 없으면 `@아이디` 텍스트로 표시 |
| Variable | `CLAUDE_MODEL` | 선택. 기본 `claude-sonnet-5-5` |
| Variable | `DIGEST_REPOS` | PR Digest용 레포 목록 |

Slack 사용자 ID는 Slack에서 프로필 → ⋮ → "멤버 ID 복사"로 얻는다.

## 실행 순서

1. **감지 확인**: Actions → PR Notify → Run workflow → `dry_run=1`
   토큰이 레포를 읽는지, 새 리뷰 요청이 잡히는지 Summary에서 확인 (Claude/Slack 호출 없음)
2. **요약 확인**: `force_pr=TrueValuekr/레포#번호`로 실행 → Summary에 요약문 확인
   (Slack이 없으면 Summary까지만, 알림 기록은 남기지 않음)
3. **Slack 연결**: `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID`, `SLACK_USER_MAP` 추가 → 2번 다시 실행해 멘션 확인
4. 이후 평일 13~19시에 PR에 리뷰어를 지정하면 30~35분 안에 자동 게시

Slack이 설정되기 전에는 정기 실행이 새 요청을 감지만 하고 Claude 호출도 건너뛴다.

## 비용 감 잡기

- Claude: PR 1건당 입력 약 5천~1만 토큰, 출력 수백 토큰. 실행 로그의 `[usage]` 줄에서 확인.
  Anthropic 콘솔에서 월 사용 한도를 먼저 걸어 둘 것.
- Actions: 비공개 레포라 실행 1회가 최소 1분으로 계산된다. 평일 하루 13회(13~19시, 30분 간격) ≈ 월 290분
  (무료 2,000분 이내). 간격을 줄이거나 시간대를 늘리면 그만큼 늘어난다.
