#!/bin/zsh
# 클립보드에 복사한 토큰을 macOS 키체인(서비스 dreamnote-agent)에 저장하고 클립보드를 비운다. 값은 출력하지 않는다.
# 사용: ops/set-secret.sh ANTHROPIC_API_KEY | SLACK_BOT_TOKEN | NOTION_TOKEN
name=$1
case $name in
  ANTHROPIC_API_KEY) prefixes=(sk-ant-) ;;
  SLACK_BOT_TOKEN) prefixes=(xoxb-) ;;
  NOTION_TOKEN) prefixes=(ntn_ secret_) ;;
  *) echo "사용법: $0 ANTHROPIC_API_KEY|SLACK_BOT_TOKEN|NOTION_TOKEN"; exit 1 ;;
esac

value=$(pbpaste | tr -d '[:space:]')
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
