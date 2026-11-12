#!/bin/zsh
# launchd(com.dreamnote.pr-notify-trigger)가 매시 0·30분에 실행한다.
# GitHub Actions 스케줄은 몇 시간씩 밀리거나 건너뛰어서, 평일 13:00~19:00 KST에만 PR Notify를 직접 깨운다.
# --now: 시간대 확인 없이 바로 실행 (테스트용)
REPO=jungmin827/dreamnote-agents
GH=/opt/homebrew/bin/gh

if [[ "$1" != "--now" ]]; then
  dow=$(TZ=Asia/Seoul date +%u)   # 1=월 … 7=일
  hm=$(TZ=Asia/Seoul date +%H%M)
  # 19:00 실행이 잠깐 늦게 뜨는 경우까지 허용
  if (( dow > 5 || hm < 1300 || hm > 1905 )); then
    echo "$(date '+%F %T') 시간대 밖이라 건너뜀"
    exit 0
  fi
fi

for attempt in 1 2 3; do
  if $GH workflow run pr-notify.yml -R $REPO; then
    echo "$(date '+%F %T') 실행 요청 완료"
    exit 0
  fi
  sleep 60   # 잠자기에서 깨어난 직후 네트워크가 아직 안 붙은 경우
done
echo "$(date '+%F %T') 실행 요청 실패" >&2
exit 1
