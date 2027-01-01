"""모델이 낸 카피를 템플릿 규칙으로 정리하는 층. 모델이 달라도 배치가 같은 수준이 되게 한다.

  headline.py : 제목 줄 나눔과 강조 (모델이 비워 둔 것만 채운다)
  crops.py    : 스크린샷에서 글자·아이콘을 자르지 않는 크롭 자리 찾기
  planner.py  : 장마다 보여 줄 화면과 크롭 고르기 (장끼리 중복, 겹침 카드, 나란히 배치 정리)
"""
from marketing_auto.normalize.headline import shape_slide
from marketing_auto.normalize.planner import normalize, strip_focus

__all__ = ["normalize", "shape_slide", "strip_focus"]
