"""아침 브리핑 아젠다 모음.

아젠다 하나는 모듈 하나다. 각 모듈은 다음을 제공한다.
  TITLE           실패 알림 등에 쓰는 이름
  ICON            Slack 게시 아이콘 이모지
  run(day) -> [str]  Slack에 보낼 메시지 목록 (메시지마다 따로 게시)
day는 briefing.Day (today, since: 직전 평일 00:00 KST부터 지금까지가 "어제" 범위).
새 아젠다는 모듈을 추가하고 AGENDAS에 이름을 넣으면 된다. 순서대로 게시된다.
"""
AGENDAS = ["tasks", "news", "servers"]
