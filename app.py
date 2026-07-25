
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional

import streamlit as st


# ------------------------------------------------------------
# 기본 설정
# ------------------------------------------------------------
st.set_page_config(
    page_title="2회 시험 대비 서·논술형 자동 채점기",
    page_icon="📝",
    layout="wide",
)

st.title("📝 2회 시험 대비 서·논술형 자동 채점기")
st.caption(
    "1~3세트 답안을 규칙 기반으로 채점합니다. "
    "핵심 의미, 방법의 특성, 오개념, 결론 방향을 함께 검사합니다."
)


# ------------------------------------------------------------
# 텍스트 처리 도구
# ------------------------------------------------------------
def normalize(text: str) -> str:
    """띄어쓰기와 문장부호 차이를 줄여 비교하기 위한 정규화."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.lower().strip()
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[\"'“”‘’.,!?·:;()\[\]{}<>/\\\-–—]", "", text)
    return text


def contains_any(text: str, variants: List[str]) -> bool:
    n = normalize(text)
    return any(normalize(v) in n for v in variants)


def contains_all_groups(text: str, groups: List[List[str]]) -> bool:
    """각 그룹에서 하나 이상의 표현이 발견되어야 함."""
    return all(contains_any(text, group) for group in groups)


def count_matched_groups(text: str, groups: List[List[str]]) -> int:
    return sum(1 for group in groups if contains_any(text, group))


def method_label(text: str) -> Optional[str]:
    """학생이 괄호로 표기한 설명 방법을 추출."""
    methods = ["정의", "예시", "인과", "분석", "비교와대조", "비교대조", "분류와구분", "분류구분"]
    n = normalize(text)
    for m in methods:
        if normalize(m) in n:
            if m in ("비교대조",):
                return "비교와 대조"
            if m in ("분류구분",):
                return "분류와 구분"
            if m == "비교와대조":
                return "비교와 대조"
            if m == "분류와구분":
                return "분류와 구분"
            return m
    return None


# ------------------------------------------------------------
# 설명 방법의 '실제 특성' 판정
# 용어만 썼다고 인정하지 않고 문장 구조도 검사
# ------------------------------------------------------------
METHOD_CHECKERS = {
    "정의": lambda t: contains_any(t, ["이란", "란", "말한다", "뜻한다", "의미한다", "이다"]),
    "예시": lambda t: contains_any(
        t,
        ["예를들어", "예로", "예에는", "등이있다", "커피숍", "도서관", "올림픽", "피겨스케이팅", "고여있는물"],
    ),
    "인과": lambda t: contains_any(
        t,
        ["때문", "므로", "으므로", "해서", "하여", "따라서", "그러므로", "결과", "원인", "점에서", "않아", "않기때문"],
    ),
    "분석": lambda t: contains_any(t, ["부분", "요소", "이루어져", "나누어", "구성"]),
    "비교와 대조": lambda t: (
        contains_any(t, ["반면", "하지만", "그러나", "달리", "차이", "공통", "보다", "와는", "이에비해"])
        or contains_all_groups(t, [["인간", "실생활전기", "쉬운과제"], ["인공지능", "정전기", "어려운과제"]])
    ),
    "분류와 구분": lambda t: contains_any(t, ["종류", "나뉜다", "분류", "구분", "묶인다", "기준에따라"]),
}


def method_is_realized(text: str, method: str) -> bool:
    checker = METHOD_CHECKERS.get(method)
    return bool(checker and checker(text))


# ------------------------------------------------------------
# 채점 결과 구조
# ------------------------------------------------------------
@dataclass
class Result:
    passed: bool
    score: int
    max_score: int
    feedback: List[str] = field(default_factory=list)
    matched: List[str] = field(default_factory=list)
    missed: List[str] = field(default_factory=list)
    misconception: Optional[str] = None


def result_card(title: str, result: Result):
    icon = "✅" if result.passed else "❌"
    st.markdown(f"### {icon} {title} — {result.score}/{result.max_score}점")
    if result.matched:
        st.success("충족: " + ", ".join(result.matched))
    if result.missed:
        st.warning("보완 필요: " + ", ".join(result.missed))
    if result.misconception:
        st.error("오개념 또는 방향 오류: " + result.misconception)
    for msg in result.feedback:
        st.write("• " + msg)


# ------------------------------------------------------------
# 공통 채점 함수
# ------------------------------------------------------------
def grade_short_answer(
    answer: str,
    required_groups: List[List[str]],
    labels: List[str],
    misconceptions: List[Tuple[List[str], str]] = None,
    conclusion_groups: List[List[str]] = None,
    max_score: int = 1,
) -> Result:
    misconceptions = misconceptions or []
    conclusion_groups = conclusion_groups or []

    matched = []
    missed = []

    for group, label in zip(required_groups, labels):
        if contains_any(answer, group):
            matched.append(label)
        else:
            missed.append(label)

    misconception_msg = None
    for variants, msg in misconceptions:
        if contains_any(answer, variants):
            misconception_msg = msg
            break

    conclusion_ok = all(contains_any(answer, g) for g in conclusion_groups)
    if conclusion_groups and not conclusion_ok:
        missed.append("요구된 결론 방향")

    passed = not missed and not misconception_msg
    score = max_score if passed else 0

    return Result(
        passed=passed,
        score=score,
        max_score=max_score,
        matched=matched,
        missed=missed,
        misconception=misconception_msg,
    )


def grade_explanation_sentence(
    answer: str,
    content_groups: List[List[str]],
    content_labels: List[str],
    allowed_methods: List[str],
    forbidden_patterns: List[Tuple[List[str], str]],
    conclusion_groups: List[List[str]],
    max_score: int = 2,
) -> Result:
    matched = []
    missed = []

    # 1) 내용 의미
    for group, label in zip(content_groups, content_labels):
        if contains_any(answer, group):
            matched.append(label)
        else:
            missed.append(label)

    # 2) 결론 방향
    conclusion_ok = all(contains_any(answer, g) for g in conclusion_groups)
    if conclusion_groups:
        if conclusion_ok:
            matched.append("결론 방향")
        else:
            missed.append("결론 방향")

    # 3) 오개념
    misconception_msg = None
    for variants, msg in forbidden_patterns:
        if contains_any(answer, variants):
            misconception_msg = msg
            break

    # 4) 설명 방법: 용어가 없어도 실제 특성이 있으면 인정
    stated = method_label(answer)
    realized = [m for m in allowed_methods if method_is_realized(answer, m)]

    method_ok = False
    if stated:
        if stated in allowed_methods and method_is_realized(answer, stated):
            method_ok = True
            matched.append(f"{stated}의 특성")
        elif stated not in allowed_methods:
            missed.append(f"허용되지 않은 방법 표기({stated})")
        else:
            missed.append(f"{stated}의 실제 특성")
    else:
        if realized:
            method_ok = True
            matched.append(f"설명 방법의 의미({', '.join(realized)})")
        else:
            missed.append("설명 방법의 실제 특성")

    passed = not missed and not misconception_msg
    score = max_score if passed else 0

    feedback = []
    if not stated and method_ok:
        feedback.append("방법 명칭은 없지만, 허용된 설명 방법의 특성이 문장에 드러나 인정했습니다.")
    elif stated and method_ok:
        feedback.append("표기한 설명 방법과 실제 문장 구조가 일치합니다.")

    return Result(
        passed=passed,
        score=score,
        max_score=max_score,
        feedback=feedback,
        matched=matched,
        missed=missed,
        misconception=misconception_msg,
    )


def grade_video_pair(
    element_answer: str,
    effect_answer: str,
    element_groups: List[List[str]],
    element_labels: List[str],
    effect_groups: List[List[str]],
    effect_labels: List[str],
    misconceptions: List[Tuple[List[str], str]],
    max_score: int = 3,
) -> Result:
    matched = []
    missed = []
    misconception_msg = None

    for variants, msg in misconceptions:
        if contains_any(element_answer + " " + effect_answer, variants):
            misconception_msg = msg
            break

    for group, label in zip(element_groups, element_labels):
        if contains_any(element_answer, group):
            matched.append(f"연출: {label}")
        else:
            missed.append(f"연출: {label}")

    for group, label in zip(effect_groups, effect_labels):
        if contains_any(effect_answer, group):
            matched.append(f"효과: {label}")
        else:
            missed.append(f"효과: {label}")

    # 연출과 효과가 최소한 한 핵심 개념을 공유하는지 점검
    shared_concept = False
    concept_pairs = [
        ["혼자", "집중", "조용"],
        ["고여", "머물", "이동하지"],
        ["감정", "경험", "철학", "감동"],
    ]
    for concepts in concept_pairs:
        if contains_any(element_answer, concepts) and contains_any(effect_answer, concepts):
            shared_concept = True
            break

    if not shared_concept:
        missed.append("연출 요소와 효과의 논리적 연결")
    else:
        matched.append("연출-효과 연결")

    passed = not missed and not misconception_msg
    score = max_score if passed else 0
    return Result(
        passed=passed,
        score=score,
        max_score=max_score,
        matched=matched,
        missed=missed,
        misconception=misconception_msg,
    )


# ------------------------------------------------------------
# 모범 답안
# 선택지가 있는 문항은 가능한 선택별 답안을 모두 제시
# ------------------------------------------------------------
MODEL_ANSWERS: Dict[str, List[str]] = {
    "1-1-㉠": [
        "비교적 쉬운 취미 생활이나 큰 노력이 필요 없는 과제",
        "비교적 쉬운 과제",
        "큰 노력이 필요 없는 과제",
    ],
    "1-1-㉡": [
        "충분히 연습하며 익숙해질 때까지 차분하게 혼자 집중한다.",
        "혼자 집중하는 시간을 가진다.",
        "혼자 공부하며 충분히 연습한다.",
    ],
    "1-1-㉢": ["사회적 억제"],
    "1-2-(1)": [
        "비교적 쉬운 과제는 커피숍이나 도서관에서 하는 것이 효율적이다. (예시)",
        "비교적 쉬운 과제는 다른 사람들과 함께 공부하는 것이 효율적이다. (예시)",
    ],
    "1-2-(2)": [
        "반면 지나치게 어렵거나 도전이 필요한 과제는 혼자 집중하는 것이 좋다. (비교와 대조)",
        "어려운 과제는 충분히 연습하며 익숙해질 때까지 혼자 집중해야 한다. (인과)",
    ],
    "1-3-시각": [
        "조용한 방이나 독서실에서 학생이 혼자 어려운 문제에 집중하는 모습을 보여 준다.",
        "빈 교실에서 학생 한 명이 차분하게 연습하는 모습을 가까운 화면으로 보여 준다.",
    ],
    "1-3-시각효과": [
        "어려운 과제는 다른 사람의 영향이 적은 곳에서 혼자 집중하는 것이 효율적임을 보여 준다."
    ],
    "1-3-청각": [
        "주변 소음을 없애고 작은 필기 소리만 들리게 한다.",
        "잔잔하고 느린 배경음악을 작게 사용하여 조용한 분위기를 만든다.",
    ],
    "1-3-청각효과": [
        "방해가 적고 차분한 환경에서 혼자 집중해야 한다는 점을 강조한다."
    ],
    "2-1-㉠": ["높은 곳에 고여 있는 물", "고여 있는 물"],
    "2-1-㉡": ["전하가 이동하지 않고 머물러 있음", "전하가 이동하지 않음", "전하가 머물러 있음"],
    "2-1-㉢": ["위험하지 않음", "감전 등의 위험이 거의 없음", "안전함"],
    "2-2-(1)": [
        "정전기는 높은 곳에 고여 있는 물과 같고, 실생활 전기는 흐르는 물과 같다. (비교와 대조)",
        "정전기는 높은 곳에 고여 있는 물에 비유할 수 있다. (예시)",
        "정전기는 전하가 이동하지 않고 머물러 있는 전기이다. (정의)",
    ],
    "2-2-(2)": [
        "정전기는 전하가 이동하지 않고 머물러 있으므로 위험하지 않다. (인과)",
        "전압은 매우 높지만 전하가 이동하지 않기 때문에 위험하지 않다. (인과)",
    ],
    "2-3-시각": [
        "높은 곳의 물탱크에 물이 가득 차 있지만 흘러내리지 않고 고여 있는 모습을 보여 준다.",
        "높은 절벽 위 웅덩이의 물이 움직이지 않고 머물러 있는 그래픽을 보여 준다.",
    ],
    "2-3-시각효과": [
        "정전기는 전하가 이동하지 않고 머물러 있는 전기라는 특징을 시각적으로 보여 준다."
    ],
    "2-3-청각": [
        "거센 물소리 대신 거의 들리지 않는 잔잔한 물소리나 무음을 사용한다.",
        "조용한 배경음과 작은 물방울 소리만 사용한다.",
    ],
    "2-3-청각효과": [
        "전하가 흐르지 않아 정전기가 위험하지 않다는 점을 강조한다."
    ],
    "3-1-㉠": [
        "로봇이 한 번의 실수 없이 완벽하게 피겨 스케이팅을 하는 경기",
        "완벽하지만 사람의 마음을 울리지 못하는 로봇의 피겨 스케이팅",
    ],
    "3-1-㉡": [
        "감정과 독자적인 철학이나 이야기가 없으므로 예술로 보기 어렵다.",
        "삶의 경험과 세상을 바라보는 관점이 없으므로 예술로 보기 어렵다.",
    ],
    "3-1-㉢": [
        "기존 미술계에 큰 변화를 가져왔고 예술의 범주를 확장할 수 있다는 상징적 가치가 있다.",
        "미술계에 변화를 가져왔다는 의미와 예술의 범주를 넓힐 수 있다는 가치가 있다.",
    ],
    "3-2-(1)": [
        "인간의 작품에는 감정과 경험이 담겨 있지만 인공 지능의 그림에는 그러한 요소가 없다. (비교와 대조)",
        "올림픽 선수의 노력에는 감동하지만 완벽한 로봇의 피겨 스케이팅에는 감동하지 않는 것과 같다. (예시)",
    ],
    "3-2-(2)": [
        "인공 지능의 그림은 예술로 보기는 어렵지만 기존 미술계에 변화를 가져왔다는 점에서 의미가 있다. (인과)",
        "또한 앞으로 예술의 범주를 확장할 수 있으므로 상징적인 가치를 지닌다. (인과)",
    ],
    "3-3-시각": [
        "화가가 자신의 삶의 경험을 떠올리며 고민하고 감정을 담아 그림을 완성하는 과정을 보여 준다.",
        "작품을 바라본 관객이 눈물을 흘리거나 깊이 감동하는 모습을 보여 준다.",
    ],
    "3-3-시각효과": [
        "인간의 예술에는 작가의 감정, 철학, 경험과 관점이 담겨 감상자에게 울림을 준다는 점을 보여 준다."
    ],
    "3-3-청각": [
        "화가의 진솔한 내레이션과 감정의 흐름이 느껴지는 음악을 사용한다.",
        "따뜻하고 감동적인 피아노나 오케스트라 음악을 사용한다.",
    ],
    "3-3-청각효과": [
        "인간 예술이 감상자의 마음을 울리고 남다른 감동을 준다는 점을 강조한다."
    ],
}


def show_models(prefix: str):
    keys = [k for k in MODEL_ANSWERS if k.startswith(prefix)]
    for key in keys:
        with st.expander(f"{key} 모범 답안"):
            for i, ans in enumerate(MODEL_ANSWERS[key], 1):
                st.write(f"{i}. {ans}")


# ------------------------------------------------------------
# 세트별 화면
# ------------------------------------------------------------
set_no = st.sidebar.radio("채점할 세트", [1, 2, 3], horizontal=True)
show_rubric = st.sidebar.toggle("교사용 채점 근거 보기", value=True)
show_models_toggle = st.sidebar.toggle("모범 답안 보기", value=True)

st.sidebar.markdown("---")
st.sidebar.info(
    "판정 원칙\n\n"
    "1. 설명 방법의 명칭이 없어도 실제 특성이 있으면 인정\n"
    "2. 방법 명칭을 썼다면 실제 문장 구조와 일치해야 함\n"
    "3. 개념 전도·결론 방향 오류는 오답\n"
    "4. 지문 밖 정보만으로 결론을 만든 경우 불인정"
)


# ============================================================
# 1세트
# ============================================================
if set_no == 1:
    st.header("1세트 — 사회적 촉진과 사회적 억제")

    st.subheader("문항 1. 표 완성")
    c1, c2, c3 = st.columns(3)
    a11 = c1.text_input("㉠ 과제의 특성", key="a11")
    a12 = c2.text_input("㉡ 효율적인 환경 및 방법", key="a12")
    a13 = c3.text_input("㉢ 관련 심리 현상", key="a13")

    st.subheader("문항 2. 설명문 작성")
    a21 = st.text_area("(1) 첫 번째 문장", height=100, key="a21")
    a22 = st.text_area("(2) 두 번째 문장", height=100, key="a22")

    st.subheader("문항 3. 영상 기획")
    c1, c2 = st.columns(2)
    with c1:
        a31v = st.text_area("시각 요소(Ⓐ)", height=100, key="a31v")
        a31e = st.text_area("시각 요소의 효과", height=100, key="a31e")
    with c2:
        a32v = st.text_area("청각 요소(Ⓑ)", height=100, key="a32v")
        a32e = st.text_area("청각 요소의 효과", height=100, key="a32e")

    if st.button("1세트 채점하기", type="primary", use_container_width=True):
        results = []

        r11 = grade_short_answer(
            a11,
            [["쉬운과제", "비교적쉬운", "큰노력이필요없는", "쉬운취미"]],
            ["쉬운 과제의 특성"],
            misconceptions=[
                (["어려운과제", "도전이필요한과제"], "사회적 촉진의 대상에 어려운 과제를 넣었습니다.")
            ],
        )
        result_card("문항 1-㉠", r11); results.append(r11)

        r12 = grade_short_answer(
            a12,
            [["혼자"], ["집중", "공부", "연습"]],
            ["혼자", "집중·공부·연습"],
            misconceptions=[
                (["함께공부", "모임", "친구들과"], "어려운 과제에 사회적 촉진의 환경을 적용했습니다.")
            ],
        )
        result_card("문항 1-㉡", r12); results.append(r12)

        r13 = grade_short_answer(
            a13,
            [["사회적억제"]],
            ["사회적 억제"],
            misconceptions=[
                (["사회적촉진"], "어려운 과제를 사회적 촉진과 연결했습니다.")
            ],
        )
        result_card("문항 1-㉢", r13); results.append(r13)

        r21 = grade_explanation_sentence(
            a21,
            content_groups=[
                ["쉬운과제", "비교적쉬운", "큰노력이필요없는"],
                ["커피숍", "도서관", "함께공부", "다른사람들과"],
            ],
            content_labels=["쉬운 과제", "함께하는 환경의 예"],
            allowed_methods=["예시", "비교와 대조"],
            forbidden_patterns=[
                (["혼자집중", "혼자공부"], "쉬운 과제에 사회적 억제 전략을 적용했습니다."),
            ],
            conclusion_groups=[["효율", "좋다", "도움"]],
        )
        result_card("문항 2-(1)", r21); results.append(r21)

        r22 = grade_explanation_sentence(
            a22,
            content_groups=[
                ["어려운과제", "도전이필요한", "지나치게어려운"],
                ["혼자"],
                ["집중", "연습", "익숙"],
            ],
            content_labels=["어려운 과제", "혼자", "집중·연습"],
            allowed_methods=["비교와 대조", "인과"],
            forbidden_patterns=[
                (["함께공부", "공부모임", "친구들과"], "어려운 과제에 사회적 촉진 전략을 적용했습니다."),
            ],
            conclusion_groups=[["좋다", "효율", "해야", "필요"]],
        )
        result_card("문항 2-(2)", r22); results.append(r22)

        # 두 문장이 서로 다른 설명 방법인지 별도 확인
        m1 = method_label(a21) or next((m for m in ["예시", "비교와 대조"] if method_is_realized(a21, m)), None)
        m2 = method_label(a22) or next((m for m in ["비교와 대조", "인과"] if method_is_realized(a22, m)), None)
        if m1 and m2 and m1 == m2:
            st.error(f"문항 2 전체 조건 위반: 두 문장에 같은 설명 방법({m1})이 사용되었습니다.")
        else:
            st.success("문항 2 전체 조건: 서로 다른 설명 방법 사용 여부를 통과했습니다.")

        r31 = grade_video_pair(
            a31v, a31e,
            element_groups=[["혼자"], ["조용", "빈교실", "방", "독서실"], ["집중", "연습", "문제"]],
            element_labels=["혼자", "방해가 적은 공간", "집중 장면"],
            effect_groups=[["어려운과제", "도전"], ["혼자"], ["집중", "효율"]],
            effect_labels=["어려운 과제", "혼자", "집중의 효율성"],
            misconceptions=[
                (["친구들과", "여럿이", "모임"], "어려운 과제를 함께하는 장면으로 표현했습니다.")
            ],
        )
        result_card("문항 3-(1) 시각", r31); results.append(r31)

        r32 = grade_video_pair(
            a32v, a32e,
            element_groups=[["조용", "무음", "잔잔", "작은소리", "소음이없"]],
            element_labels=["조용한 청각 환경"],
            effect_groups=[["방해", "조용", "차분"], ["혼자", "집중"]],
            effect_labels=["방해가 적음", "혼자 집중"],
            misconceptions=[
                (["경쾌", "큰소리", "웅장", "사람들소리"], "쉬운 과제 장면의 청각 특성을 적용했습니다.")
            ],
        )
        result_card("문항 3-(2) 청각", r32); results.append(r32)

        total = sum(r.score for r in results)
        max_total = sum(r.max_score for r in results)
        st.metric("1세트 총점", f"{total}/{max_total}")

    if show_models_toggle:
        st.markdown("---")
        st.subheader("선택 가능한 모범 답안")
        show_models("1-")


# ============================================================
# 2세트
# ============================================================
elif set_no == 2:
    st.header("2세트 — 정전기의 특징")

    st.subheader("문항 1. 표 완성")
    c1, c2, c3 = st.columns(3)
    a11 = c1.text_input("㉠ 물의 상태에 비유", key="b11")
    a12 = c2.text_input("㉡ 전하의 상태", key="b12")
    a13 = c3.text_input("㉢ 위험성", key="b13")

    st.subheader("문항 2. 설명문 작성")
    a21 = st.text_area("(1) 첫 번째 문장", height=100, key="b21")
    a22 = st.text_area("(2) 두 번째 문장", height=100, key="b22")

    st.subheader("문항 3. 영상 기획")
    c1, c2 = st.columns(2)
    with c1:
        a31v = st.text_area("시각 요소(Ⓐ)", height=100, key="b31v")
        a31e = st.text_area("시각 요소의 효과", height=100, key="b31e")
    with c2:
        a32v = st.text_area("청각 요소(Ⓑ)", height=100, key="b32v")
        a32e = st.text_area("청각 요소의 효과", height=100, key="b32e")

    if st.button("2세트 채점하기", type="primary", use_container_width=True):
        results = []

        r11 = grade_short_answer(
            a11,
            [["고여있는물", "고인물", "물탱크", "높은곳에고여"]],
            ["고여 있는 물"],
            misconceptions=[
                (["흐르는물", "폭포", "강물"], "실생활 전기의 비유를 정전기에 적용했습니다.")
            ],
        )
        result_card("문항 1-㉠", r11); results.append(r11)

        r12 = grade_short_answer(
            a12,
            [["전하"], ["이동하지", "머물러", "정지"]],
            ["전하", "이동하지 않고 머무름"],
            misconceptions=[
                (["전하가이동", "전하가흐름"], "실생활 전기의 특성을 정전기에 적용했습니다.")
            ],
        )
        result_card("문항 1-㉡", r12); results.append(r12)

        r13 = grade_short_answer(
            a13,
            [["위험하지", "안전", "위험이없", "피해가없"]],
            ["위험하지 않음"],
            misconceptions=[
                (["위험하다", "감전된다", "피해가크다"], "정전기의 위험성을 반대로 서술했습니다.")
            ],
        )
        result_card("문항 1-㉢", r13); results.append(r13)

        r21 = grade_explanation_sentence(
            a21,
            content_groups=[
                ["정전기"],
                ["고여있는물", "전하가이동하지", "전하가머물러"],
            ],
            content_labels=["정전기", "고여 있거나 이동하지 않는 특성"],
            allowed_methods=["비교와 대조", "예시", "정의"],
            forbidden_patterns=[
                (["흐르는물과같", "전하가이동한다", "전하가흐른다"], "실생활 전기의 특성을 정전기에 적용했습니다."),
            ],
            conclusion_groups=[["같다", "이다", "비유", "머물", "고여"]],
        )
        result_card("문항 2-(1)", r21); results.append(r21)

        r22 = grade_explanation_sentence(
            a22,
            content_groups=[
                ["전하"],
                ["이동하지", "머물러"],
                ["위험하지", "안전", "피해가없"],
            ],
            content_labels=["전하", "이동하지 않음", "위험하지 않음"],
            allowed_methods=["인과"],
            forbidden_patterns=[
                (["전압이낮아서", "전하가이동해서위험하지"], "위험하지 않은 원인을 잘못 설명했습니다."),
                (["위험하다", "감전된다"], "결론 방향이 지문과 반대입니다."),
            ],
            conclusion_groups=[["위험하지", "안전", "피해가없"]],
        )
        result_card("문항 2-(2)", r22); results.append(r22)

        m1 = method_label(a21) or next((m for m in ["비교와 대조", "예시", "정의"] if method_is_realized(a21, m)), None)
        m2 = method_label(a22) or next((m for m in ["인과"] if method_is_realized(a22, m)), None)
        if m1 and m2 and m1 == m2:
            st.error(f"문항 2 전체 조건 위반: 두 문장에 같은 설명 방법({m1})이 사용되었습니다.")
        else:
            st.success("문항 2 전체 조건: 서로 다른 설명 방법 사용 여부를 통과했습니다.")

        r31 = grade_video_pair(
            a31v, a31e,
            element_groups=[["고여", "물탱크", "웅덩이", "호수"], ["움직이지", "흐르지", "머물러"]],
            element_labels=["고여 있는 물", "움직이지 않는 상태"],
            effect_groups=[["전하"], ["이동하지", "머물러", "정지"]],
            effect_labels=["전하", "이동하지 않는 특성"],
            misconceptions=[
                (["폭포", "콸콸", "흐르는강", "물레방아"], "실생활 전기 장면의 시각 요소를 적용했습니다.")
            ],
        )
        result_card("문항 3-(1) 시각", r31); results.append(r31)

        r32 = grade_video_pair(
            a32v, a32e,
            element_groups=[["조용", "무음", "잔잔", "작은물소리"]],
            element_labels=["조용한 소리"],
            effect_groups=[["전하", "정전기"], ["이동하지", "머물러", "위험하지", "안전"]],
            effect_labels=["정전기·전하", "이동하지 않거나 위험하지 않음"],
            misconceptions=[
                (["웅장", "거센물소리", "큰소리", "콸콸"], "실생활 전기 장면의 청각 요소를 적용했습니다.")
            ],
        )
        result_card("문항 3-(2) 청각", r32); results.append(r32)

        total = sum(r.score for r in results)
        max_total = sum(r.max_score for r in results)
        st.metric("2세트 총점", f"{total}/{max_total}")

    if show_models_toggle:
        st.markdown("---")
        st.subheader("선택 가능한 모범 답안")
        show_models("2-")


# ============================================================
# 3세트
# ============================================================
else:
    st.header("3세트 — 인공 지능이 그린 그림을 바라보는 시각")

    st.subheader("문항 1. 표 완성")
    c1, c2, c3 = st.columns(3)
    a11 = c1.text_input("㉠ 올림픽 경기에 비유", key="c11")
    a12 = c2.text_input("㉡ 예술로 볼 수 있는가(근거 포함)", key="c12")
    a13 = c3.text_input("㉢ 예술로서의 가치", key="c13")

    st.subheader("문항 2. 설명문 작성")
    a21 = st.text_area("(1) 첫 번째 문장", height=100, key="c21")
    a22 = st.text_area("(2) 두 번째 문장", height=100, key="c22")

    st.subheader("문항 3. 영상 기획")
    c1, c2 = st.columns(2)
    with c1:
        a31v = st.text_area("시각 요소(Ⓐ)", height=100, key="c31v")
        a31e = st.text_area("시각 요소의 효과", height=100, key="c31e")
    with c2:
        a32v = st.text_area("청각 요소(Ⓑ)", height=100, key="c32v")
        a32e = st.text_area("청각 요소의 효과", height=100, key="c32e")

    if st.button("3세트 채점하기", type="primary", use_container_width=True):
        results = []

        r11 = grade_short_answer(
            a11,
            [["로봇"], ["피겨스케이팅", "스케이팅"], ["완벽", "실수없이"]],
            ["로봇", "피겨 스케이팅", "완벽함"],
            misconceptions=[
                (["인간선수의노력", "인간의열정"], "인간 예술의 비유를 인공 지능 예술에 적용했습니다.")
            ],
        )
        result_card("문항 1-㉠", r11); results.append(r11)

        r12 = grade_short_answer(
            a12,
            [
                ["감정이없", "철학이없", "경험이없", "관점이없", "이야기가없", "감정을느끼지못"],
                ["예술로보기어렵", "예술이아니", "예술로볼수없"],
            ],
            ["인간적 내면 요소의 부재", "예술로 보기 어려움"],
            misconceptions=[
                (["감정과철학이있", "삶의경험이담겨", "예술로볼수있다"], "인간 예술의 특성을 인공 지능 그림에 적용했습니다.")
            ],
        )
        result_card("문항 1-㉡", r12); results.append(r12)

        # ㉢은 두 근거를 모두 요구하되, 하나만 있으면 부분점수
        g1 = contains_any(a13, ["미술계에큰변화", "기존미술계에변화", "미술계를변화"])
        g2 = contains_any(a13, ["예술의범주를확장", "예술범주확장", "예술의범주를넓"])
        value = contains_any(a13, ["가치", "의미", "상징"])
        misconception = contains_any(a13, ["가치가없", "의미가없", "쓸모가없"])
        matched, missed = [], []
        if g1: matched.append("미술계 변화")
        else: missed.append("미술계 변화")
        if g2: matched.append("예술 범주 확장")
        else: missed.append("예술 범주 확장")
        if value: matched.append("가치·의미 결론")
        else: missed.append("가치·의미 결론")
        if misconception:
            r13 = Result(False, 0, 2, matched=matched, missed=missed,
                         misconception="인공 지능 그림에 가치가 없다고 결론지었습니다.")
        else:
            score = 2 if g1 and g2 and value else (1 if (g1 or g2) and value else 0)
            r13 = Result(score == 2, score, 2, matched=matched, missed=missed)
        result_card("문항 1-㉢", r13); results.append(r13)

        r21 = grade_explanation_sentence(
            a21,
            content_groups=[
                ["인간의예술", "인간의작품", "작가"],
                ["인공지능", "ai"],
                ["감정", "철학", "경험", "관점", "환경", "이야기"],
            ],
            content_labels=["인간 예술", "인공 지능 그림", "내면·경험 요소"],
            allowed_methods=["비교와 대조", "예시"],
            forbidden_patterns=[
                (["인공지능도감정을느낀", "인공지능의삶의경험", "인공지능의철학이담"], "인간 예술의 특성을 인공 지능 그림에 적용했습니다."),
            ],
            conclusion_groups=[["다르", "없", "어렵", "감동하지"]],
        )
        result_card("문항 2-(1)", r21); results.append(r21)

        r22 = grade_explanation_sentence(
            a22,
            content_groups=[
                ["인공지능", "ai"],
                ["미술계에변화", "예술의범주를확장", "예술범주를넓"],
                ["가치", "의미", "상징"],
            ],
            content_labels=["인공 지능 그림", "가치의 근거", "가치·의미 결론"],
            allowed_methods=["인과"],
            forbidden_patterns=[
                (["가치가없", "의미가없"], "지문의 결론과 반대로 가치가 없다고 서술했습니다."),
                (["감정이있기때문에가치", "철학이있어서가치"], "인간 예술의 특성을 AI 그림의 가치 근거로 사용했습니다."),
            ],
            conclusion_groups=[["가치", "의미", "상징"]],
        )
        result_card("문항 2-(2)", r22); results.append(r22)

        m1 = method_label(a21) or next((m for m in ["비교와 대조", "예시"] if method_is_realized(a21, m)), None)
        m2 = method_label(a22) or next((m for m in ["인과"] if method_is_realized(a22, m)), None)
        if m1 and m2 and m1 == m2:
            st.error(f"문항 2 전체 조건 위반: 두 문장에 같은 설명 방법({m1})이 사용되었습니다.")
        else:
            st.success("문항 2 전체 조건: 서로 다른 설명 방법 사용 여부를 통과했습니다.")

        r31 = grade_video_pair(
            a31v, a31e,
            element_groups=[
                ["화가", "작가", "인간"],
                ["감정", "경험", "철학", "관점", "고민", "삶"],
                ["그림", "작품", "창작"],
            ],
            element_labels=["인간 창작자", "감정·경험·철학", "창작 과정"],
            effect_groups=[
                ["감정", "경험", "철학", "관점"],
                ["감동", "울림", "마음을울"],
            ],
            effect_labels=["인간 예술의 내면 요소", "감상자의 감동"],
            misconceptions=[
                (["로봇이완벽", "기계가그림", "알고리즘만"], "감정이 없는 기술 장면을 인간 예술 장면에 적용했습니다.")
            ],
        )
        result_card("문항 3-(1) 시각", r31); results.append(r31)

        r32 = grade_video_pair(
            a32v, a32e,
            element_groups=[["감동", "따뜻", "감정", "피아노", "오케스트라", "내레이션"]],
            element_labels=["감정을 전달하는 소리"],
            effect_groups=[["감정", "감동", "울림", "마음을울"], ["인간", "예술", "작품"]],
            effect_labels=["감동·울림", "인간 예술과의 연결"],
            misconceptions=[
                (["기계음", "메트로놈", "차갑고정형화"], "감정 없는 완벽한 기술 장면의 청각 요소를 적용했습니다.")
            ],
        )
        result_card("문항 3-(2) 청각", r32); results.append(r32)

        total = sum(r.score for r in results)
        max_total = sum(r.max_score for r in results)
        st.metric("3세트 총점", f"{total}/{max_total}")

    if show_models_toggle:
        st.markdown("---")
        st.subheader("선택 가능한 모범 답안")
        show_models("3-")


# ------------------------------------------------------------
# 교사용 채점 원칙
# ------------------------------------------------------------
if show_rubric:
    st.markdown("---")
    st.subheader("교사용 자동 채점 원칙")
    st.markdown(
        """
1. **의미 중심 인정**  
   설명 방법의 명칭을 쓰지 않았더라도, 예시·인과·비교와 대조 등의 구조가 실제 문장에 드러나면 인정합니다.

2. **방법 표기와 실제 특성의 일치**  
   학생이 `(인과)`라고 썼더라도 원인과 결과가 없으면 통과시키지 않습니다.  
   학생이 `(비교와 대조)`라고 썼더라도 두 대상의 공통점이나 차이가 드러나지 않으면 통과시키지 않습니다.

3. **개념 전도 방지**  
   쉬운 과제에 '혼자 집중', 정전기에 '흐르는 물', AI 그림에 '감정과 삶의 경험'을 적용하는 식의 전도는 오답 처리합니다.

4. **결론 방향 확인**  
   정전기는 위험하지 않음, AI 그림은 예술로 보기 어렵지만 가치가 있음처럼 지문이 요구한 결론이 명확해야 합니다.

5. **선택 가능한 답안 인정**  
   문항이 허용하는 여러 설명 방법과 표현을 모범 답안으로 함께 제시합니다. 학생 답안은 문구 일치가 아니라 의미 일치로 판정합니다.

6. **최종 확인 필요**  
   이 앱은 규칙 기반 보조 채점기입니다. 창의적인 표현, 중의적 문장, 오탈자가 심한 답안은 교사의 최종 검토가 필요합니다.
        """
    )
