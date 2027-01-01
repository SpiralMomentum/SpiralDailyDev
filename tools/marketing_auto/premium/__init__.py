"""고급형 스타일 모음. 배치 계산과 검사는 tools/marketing 의 것을 그대로 쓰고, 그리는 방법만 더한다.

  styles.py   : 스타일 정의 (PREMIUM_STYLES)
  tones.py    : 브랜드 색 하나에서 한 벌의 색을 만든다 (순수 함수)
  backdrop.py : 네 장이 이어지는 배경
  device.py   : 상표 없는 얇은 기기, 두께가 있는 3D 기기, 그림자
  lift.py     : 화면에서 들어 올릴 한 덩어리 고르기
  caption.py  : 앱 표시, 굵기 대비가 있는 제목, 본문
  dress.py    : 기본 프리셋을 고급형으로 바꾸고 렌더러에 연결한다
"""
from marketing_auto.premium.dress import dress, register, tall
from marketing_auto.premium.styles import PREMIUM_STYLES

__all__ = ["PREMIUM_STYLES", "dress", "register", "tall"]
