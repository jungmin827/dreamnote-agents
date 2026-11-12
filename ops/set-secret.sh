#!/bin/zsh
# 토큰을 macOS 키체인(서비스 dreamnote-agent)에 저장한다. 값은 출력하지 않는다.
# 사용: ops/set-secret.sh ANTHROPIC_API_KEY | SLACK_BOT_TOKEN | NOTION_TOKEN
#   터미널 앱에서 실행하면 화면에 보이지 않게 붙여넣기로 입력받고, 그 외(Claude Code의 ! 등)에는 클립보드 값을 쓴다.
#   토큰을 명령어 인자로 넘기지 말 것 — 셸 기록과 대화 기록에 남는다.
name=$1
case $name in
  ANTHROPIC_API_KEY) prefixes=(sk-ant-) ;;
  SLACK_BOT_TOKEN) prefixes=(xoxb-) ;;
  NOTION_TOKEN) prefixes=(ntn_ secret_) ;;
  *) echo "사용법: $0 ANTHROPIC_API_KEY|SLACK_BOT_TOKEN|NOTION_TOKEN"; exit 1 ;;
esac

if [[ -t 0 ]]; then
  read -rs "value?$name 붙여넣기 (화면에 표시되지 않음): "; echo
  value=${value//[[:space:]]/}
else
  value=$(pbpaste | tr -d '[:space:]')
fi
for p in $prefixes; do
  if [[ $value == $p* ]]; then
    security add-generic-password -U -s dreamnote-agent -a "$name" -w "$value" \
      && echo "$name 저장 완료 (${p}…, 길이 ${#value})"
    printf '' | pbcopy
    exit 0
  fi
done
echo "클립보드 값이 $name 형식(${prefixes[*]}…)이 아니라 저장하지 않았어요"
exit 1
