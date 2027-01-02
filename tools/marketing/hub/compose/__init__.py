"""앱 하나의 채널별 초안 만들기.

  profiles.py : 채널별 글의 성격과 길이 (정적 데이터)
  facts.py    : 사실 목록, 개발 사실, 확인된 링크
  text.py     : 프롬프트, 검사, 템플릿 대체 문구, 생성 (부수효과는 모델 호출뿐)
  media.py    : 기존 소재 고르기, 렌더, 여백 채우기, 영상 마무리
  run.py      : 위를 묶어 draft 저장 (승인은 하지 않는다)
"""
import sys
from pathlib import Path

_TOOLS = str(Path(__file__).resolve().parents[3])
if _TOOLS not in sys.path:
    sys.path.append(_TOOLS)   # marketing_auto 를 쓰기 위해. 끝에 붙여 tools/common 이 marketing/common 을 가리지 않게 한다
