"""채널별 글의 성격. 길이는 플랫폼 한도가 아니라 우리 목표치이며, 한도는 채널 모듈의 validate 가 본다."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class Profile:
    angle: str                 # 모델에 주는 글의 성격
    opener: str                # 템플릿 첫 문장. {name} {obj}(을/를)
    closer: str
    chars: tuple = (60, 300)   # 본문 목표 길이
    tags: int = 3
    title_max: int = 0         # 0 = 제목 없음
    link: bool = True
    layout: str = "lines"      # lines | bullets | plain_article | markdown
    dev: bool = False          # 개발 사실을 함께 쓴다
    ascii_tags: bool = False
    base_tags: tuple = ("앱",)


DEFAULT = Profile("짧은 앱 소개", "{name}{obj} 소개해요.", "의견이 있다면 남겨 주세요.")

PROFILES: Mapping[str, Profile] = MappingProxyType({
    "bluesky": Profile("혼자 만드는 개발자의 가벼운 근황", "요즘 만지고 있는 앱은 {name}예요.", "써 보고 싶은 분이 있을까요?",
                       (40, 130), 2),
    "threads": Profile("독자에게 질문을 던지고 답하는 대화체", "{name}, 어떤 앱인지 궁금하세요?", "여러분은 어떤 점이 눈에 들어오나요?",
                       (60, 250), 1),
    "x": Profile("핵심 한두 가지만 말하는 아주 짧은 글", "{name}, 짧게 소개해요.", "", (30, 100), 1, link=False),
    "mastodon": Profile("기능을 차분히 설명하는 글. 과장 없이", "직접 만든 앱 {name}{obj} 공유해요.", "궁금한 점은 답글로 물어봐 주세요.",
                        (60, 280), 3),
    "instagram": Profile("이미지를 넘겨 보게 하는 캡션. 첫 줄이 짧다", "{name} 화면을 모아 봤어요.", "옆으로 넘겨서 화면을 확인해 보세요.",
                         (80, 400), 5),
    "facebook": Profile("처음 보는 사람에게 앱을 소개하는 친근한 글", "안녕하세요. {name}{obj} 소개할게요.", "궁금한 점이 있으면 댓글로 남겨 주세요.",
                        (100, 450), 3),
    "linkedin": Profile("만든 사람이 기능을 담담하게 정리하는 글. 이유나 경험을 지어내지 않는다",
                        "{name}{obj} 만들면서 담은 기능을 정리했어요.", "제품을 만드는 분들의 의견을 듣고 싶어요.", (80, 600), 3),
    "telegram": Profile("구독자에게 보내는 소식. 요점을 나열한다", "{name} 소식이에요.", "", (60, 350), 2, layout="bullets"),
    "discord": Profile("커뮤니티 공지. 요점을 나열하고 의견을 청한다", "{name} 안내예요.", "의견은 이 채널에 남겨 주세요.", (60, 350), 0,
                       layout="bullets"),
    "pinterest": Profile("저장해 두고 볼 핀 설명", "{name}의 화면과 기능을 한데 담았어요.", "나중에 보려면 저장해 두세요.", (60, 300), 3, 90),
    "youtube": Profile("짧은 세로 영상의 제목과 설명", "{name} 화면을 영상으로 담았어요.", "영상에서 화면 흐름을 볼 수 있어요.", (80, 500), 5, 60),
    "devto": Profile("개발자가 읽는 개발기. 마크다운 소제목(##)으로 나누고 무엇을 만들었는지, 기능, 구현을 설명한다",
                     "{name}{obj} 만들고 있어요. 어떤 기능을 담았고 무엇으로 구현했는지 적어 봤어요.",
                     "비슷한 앱을 만들어 본 분이 있다면 의견을 남겨 주세요.", (200, 2000), 4, 80, layout="markdown", dev=True,
                     ascii_tags=True, base_tags=("flutter", "mobile", "showdev")),
    "tiktok": Profile("영상에 붙는 한두 문장 캡션", "{name} 화면을 그대로 담았어요.", "", (20, 120), 3, link=False),
    "reddit": Profile("만든 사람임을 밝히고 피드백을 구하는 글. 완성도나 계획을 지어내지 않는다", "제가 만든 앱 {name}에 대한 의견을 듣고 싶어요.",
                      "불편해 보이는 점이 있다면 알려 주세요.", (80, 600), 0, 100),
    "producthunt": Profile("제품 설명. title 은 앱이 하는 일을 한 줄로 적은 태그라인", "{name}{obj} 공개해요.", "써 본 느낌을 들려주세요.",
                           (60, 350), 0, 60),
    "naver_blog": Profile("검색으로 들어온 사람에게 화면 순서대로 설명하는 블로그 글", "오늘은 {name}{obj} 소개할게요.",
                          "읽어 주셔서 고마워요.", (120, 1500), 5, 50, layout="plain_article"),
    "tistory": Profile("기능별로 나눠 정리하는 블로그 글", "{name}의 기능을 나눠서 정리했어요.", "빠진 내용이 있다면 댓글로 알려 주세요.",
                       (120, 1500), 5, 50, layout="plain_article"),
    "brunch": Profile("만든 사람의 차분한 기록. 지어낸 일화는 쓰지 않는다", "{name}{obj} 만들며 담은 것들을 적어 두려고 해요.",
                      "여기까지가 지금의 모습이에요.", (120, 1500), 3, 40, layout="plain_article"),
    "clien": Profile("직접홍보 게시판에 올리는 정직한 소개. 만든 사람임을 밝힌다", "직접 만든 앱 {name}{obj} 홍보하러 왔어요.",
                     "문의는 댓글로 남겨 주세요.", (100, 700), 0, 50, layout="bullets"),
    "dcinside": Profile("만든 사람임을 밝히는 짧은 소개", "앱을 만들었는데 이름은 {name}예요.", "고칠 점이 있으면 댓글로 알려 주세요.",
                        (60, 400), 0, 35),
    "medium": Profile("개발 과정과 구성을 설명하는 글", "{name}의 구성과 구현을 정리한 글이에요.", "다음 글에서 이어서 정리할게요.",
                      (150, 1800), 3, 80, layout="plain_article", dev=True),
    "kakao": Profile("채널 친구에게 보내는 짧은 소식", "{name} 소식을 전해요.", "자세한 내용은 채널로 물어봐 주세요.", (40, 250), 2),
})


def profile_of(channel_id: str) -> Profile:
    return PROFILES.get(channel_id, DEFAULT)
