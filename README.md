# dreamnote-agents

개인 테스트용 개발팀 자동화 모음. 첫 번째는 평일 09:00(KST)에 여러 레포의 PR을 요약해 Slack에 올리는 **PR 다이제스트**.

## 구조

```
.github/workflows/pr-digest.yml   # 스케줄 + 수동 실행
scripts/pr_digest.py              # gh로 PR 수집 → Claude API 요약 → Slack/Actions 요약 게시
```

동작: `gh`로 PR 메타데이터와 diff 일부를 미리 모은 뒤 Claude API를 **한 번만** 호출해 요약한다.
에이전트에게 도구 권한을 주지 않으므로 비용·위험이 작다.

## 설정 (Settings → Secrets and variables → Actions)

| 종류 | 이름 | 값 |
| --- | --- | --- |
| Secret | `ANTHROPIC_API_KEY` | 개인 Anthropic API 키 |
| Secret | `ORG_READ_TOKEN` | TrueValuekr 대상 fine-grained 토큰 (Pull requests/Contents: Read) |
| Secret | `SLACK_BOT_TOKEN` | Slack 앱 승인 후 `xoxb-...` (없으면 Slack 게시만 건너뜀) |
| Variable | `DIGEST_REPOS` | `TrueValuekr/레포1 TrueValuekr/레포2` (공백 구분) |
| Variable | `SLACK_CHANNEL_ID` | `C0...` |
| Variable | `CLAUDE_MODEL` | 선택. 기본 `claude-sonnet-5-5`, 더 아끼려면 `claude-haiku-5-5` |

## 실행 순서

1. **DRY RUN**: Actions → PR Digest → Run workflow → `dry_run=1`
   토큰이 레포를 읽는지, 수집 내용이 맞는지 Summary에서 확인 (Claude/Slack 호출 없음)
2. **요약 확인**: `dry_run=0`으로 실행 → Summary에 요약문이 나오는지 확인
   (Slack 토큰이 아직 없으면 여기까지만)
3. **Slack 연결**: 앱 승인 후 `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID` 추가 → 다시 실행
4. 이후 평일 09:00 KST 자동 실행 (월요일은 주말 포함 72시간)

토큰 승인 전에는 TrueValuekr 레포를 읽을 수 없으니, 그동안은 `DIGEST_REPOS`에
공개 레포(예: `cli/cli`)를 넣어 1~2단계를 미리 검증해 두면 된다.

## 비용 감 잡기

PR 10건 기준 입력 약 2~4만 토큰, 출력 1~2천 토큰 수준. 실행 로그의 `[usage]` 줄에서 실제 사용량 확인.
Anthropic 콘솔에서 월 사용 한도를 먼저 걸어 둘 것.
