"""스크립트 공용 헬퍼: gh CLI 호출, Claude API, Slack 게시, Actions 요약."""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request


def gh(args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])} 실패: {result.stderr.strip()}")
    return result.stdout


def call_claude(system, content, max_tokens, schema=None):
    """schema(JSON Schema)를 주면 구조화 출력으로 받아 dict로 돌려준다."""
    body = {
        "model": os.environ.get("CLAUDE_MODEL") or "claude-sonnet-5-5",
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "fallbacks": "default",  # 안전 분류기가 거절하면 서버가 다른 모델로 다시 시도
    }
    if schema:
        body["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body).encode(),
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "anthropic-beta": "server-side-fallback-2026-07-01",
            "content-type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Claude API {e.code}: {e.read().decode(errors='replace')[:500]}") from e
    usage = data.get("usage", {})
    print(f"[usage] model={data.get('model')} input={usage.get('input_tokens')} "
          f"output={usage.get('output_tokens')}", file=sys.stderr)
    if data.get("stop_reason") == "refusal":
        raise RuntimeError(f"Claude가 요청을 거절함: {data.get('stop_details')}")
    if data.get("stop_reason") == "max_tokens":
        print(f"[warn] max_tokens({max_tokens})에 걸려 응답이 잘림", file=sys.stderr)
    text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text").strip()
    return json.loads(text) if schema else text


def slack_configured():
    return bool(os.environ.get("SLACK_BOT_TOKEN") and os.environ.get("SLACK_CHANNEL_ID"))


def post_slack(text, username, icon_emoji, channel=None, thread_ts=None):
    """게시했으면 Slack 응답(channel, ts 포함), 토큰/채널이 없어 건너뛰었으면 None.
    thread_ts를 주면 그 메시지의 스레드 답글로 게시한다."""
    if not slack_configured():
        print("[slack] 토큰/채널이 없어 게시를 건너뜀", file=sys.stderr)
        return None
    payload = {"channel": channel or os.environ["SLACK_CHANNEL_ID"], "text": text, "username": username,
               "icon_emoji": icon_emoji, "unfurl_links": False}
    if thread_ts:
        payload["thread_ts"] = thread_ts
    req = urllib.request.Request(
        "https://slack.com/api/chat.postMessage",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}",
                 "Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.load(resp)
    if not result.get("ok"):
        raise RuntimeError(f"Slack 게시 실패: {result.get('error')}")
    print("[slack] 게시 완료", file=sys.stderr)
    return result


def write_summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")
