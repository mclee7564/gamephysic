import streamlit as st
from pathlib import Path

st.set_page_config(page_title="CASE 307 | 사라진 연구 기록", page_icon="🔎", layout="wide")

BASE_DIR = Path(__file__).parent
ASSET_DIR = BASE_DIR / "assets"

SUSPECTS = {
    "김도윤": {
        "age": 24,
        "role": "화학 연구원",
        "traits": "오른손잡이",
        "items": ["검은색 볼펜", "라이터"],
        "image": "kim_doyoon.png",
        "statement": "사건 당시 연구실 근처에 잠깐 들렀다고 진술했다."
    },
    "이서연": {
        "age": 27,
        "role": "물리 연구원",
        "traits": "왼손잡이",
        "items": ["파란색 볼펜", "온도계"],
        "image": "lee_seoyeon.png",
        "statement": "사건 당시 온도 측정 장비를 정리하고 있었다고 진술했다."
    },
    "박민준": {
        "age": 31,
        "role": "시설 관리 담당자",
        "traits": "오른손잡이",
        "items": ["검은색 볼펜", "자석"],
        "image": "park_minjun.png",
        "statement": "사건 당시 보관함 주변 시설을 점검했다고 진술했다."
    },
}

def asset(name):
    path = ASSET_DIR / name
    if path.exists():
        return str(path)
    return None

def show_image(name, caption=None, width=None):
    path = asset(name)
    if path:
        st.image(path, caption=caption, use_container_width=(width is None))
    else:
        st.info(f"이미지 파일을 찾을 수 없습니다: assets/{name}")

def init_state():
    defaults = {
        "page": "home",
        "found": [],
        "suspect_panel": False,
        "selected_suspect": None,
        "answer_age": 0,
        "accusation": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

init_state()

st.markdown("""
<style>
.stApp { background: #111827; color: #edf2f7; }
.block-container { max-width: 1120px; padding-top: 2rem; }
div[data-testid="stMetric"] { background: #202b3d; padding: 12px; border-radius: 10px; }
.stButton > button { border-radius: 8px; min-height: 2.7rem; }
h1, h2, h3 { color: #f4f6fb; }
.small-note { color: #bac5d6; font-size: 0.92rem; }
</style>
""", unsafe_allow_html=True)

def mark_found(key):
    if key not in st.session_state.found:
        st.session_state.found.append(key)

def go(page):
    st.session_state.page = page

def suspect_cards():
    cols = st.columns(3)
    for col, (name, data) in zip(cols, SUSPECTS.items()):
        with col:
            show_image(data["image"], name)
            st.markdown(f"**{name} · {data['age']}세**")
            st.caption(data["role"])
            if st.button(f"{name} 조사", key=f"inspect_{name}", use_container_width=True):
                st.session_state.selected_suspect = name
                st.session_state.suspect_panel = True

def suspect_panel():
    if st.session_state.suspect_panel and st.session_state.selected_suspect:
        name = st.session_state.selected_suspect
        data = SUSPECTS[name]
        with st.expander(f"🗒️ {name}의 조사 기록", expanded=True):
            c1, c2 = st.columns([1, 2])
            with c1:
                show_image(data["image"])
            with c2:
                st.write(f"**나이:** {data['age']}세")
                st.write(f"**직업:** {data['role']}")
                st.write(f"**특징:** {data['traits']}")
                st.write("**소지품:** " + ", ".join(data["items"]))
                st.write(f"**진술:** {data['statement']}")
            if st.button("닫기", key="close_suspect"):
                st.session_state.suspect_panel = False
                st.session_state.selected_suspect = None
                st.rerun()

def evidence_page():
    st.title("🔎 현장 조사")
    st.write("방 안의 단서를 조사해 사건의 진상을 밝혀내자.")
    tabs = st.tabs(["① 번진 메모", "② 숫자 문제", "③ 금속 막대"])

    with tabs[0]:
        st.subheader("증거 1. 번진 메모지")
        st.write("현장에서 잉크가 번진 메모지가 발견되었다. 용의자들의 볼펜으로 같은 조건에서 잉크를 번지게 한 비교 결과를 살펴보자.")
        show_image("laboratory.png", "연구실")
        st.markdown("**현장 메모와 용의자 볼펜의 번짐 비교**")
        show_image("ink_comparison.png", "현장 메모와 세 용의자의 볼펜으로 만든 비교 결과")
        compare = st.columns(3)
        samples = [
            ("김도윤의 검은색 볼펜", "검은색 잉크가 퍼지며 가장자리 주변에 옅은 회색 번짐이 나타남", "🖊️"),
            ("이서연의 파란색 볼펜", "파란색 잉크가 번지며 푸른색 얼룩이 남음", "🖊️"),
            ("박민준의 검은색 볼펜", "검은색 잉크가 퍼지며 가장자리 주변에 옅은 회색 번짐이 나타남", "🖊️"),
        ]
        for col, (title, desc, icon) in zip(compare, samples):
            with col:
                st.markdown(f"**{icon} {title}**")
                st.info(desc)
        st.warning("현장 메모의 잉크는 검은색이며, 번진 모양은 김도윤과 박민준의 비교 결과와 유사하다.")
        st.caption("과학 개념: 잉크의 성질과 물에 의한 번짐")
        if st.button("증거 1 조사 완료", key="e1"):
            mark_found("ink")
            st.success("잉크 비교 결과를 기록했다.")

    with tabs[1]:
        st.subheader("증거 2. 숫자가 적힌 메모")
        st.write("메모에는 다음과 같은 과학 문제가 적혀 있다. 문제를 풀어 결과값을 확인하자.")
        st.markdown("### 속력 계산")
        st.markdown("어떤 물체가 **120 m**를 이동하는 데 **5초**가 걸렸다. 이 물체의 평균 속력은 얼마일까?")
        st.latex(r"\\text{속력} = \\frac{\\text{이동 거리}}{\\text{걸린 시간}}")
        st.number_input("계산한 값을 입력하세요.", min_value=0, max_value=200, step=1, key="answer_age")
        if st.button("정답 확인", key="check_age"):
            if st.session_state.answer_age == 24:
                st.success("정답! 결과값은 24이다. 용의자들의 나이와 비교해 보자.")
                mark_found("age")
            else:
                st.error("다시 계산해 보자. 거리와 시간을 확인해 봐!")
        st.caption("과학 개념: 속력 = 이동 거리 ÷ 걸린 시간")

    with tabs[2]:
        st.subheader("증거 3. 길어진 금속 막대")
        show_image("storage_room.png", "보관함 주변")
        st.write("보관함 근처에서 평소보다 길어진 금속 막대가 발견되었다.")
        st.write("금속은 열을 받으면 일반적으로 길이가 늘어나는 **열팽창** 현상을 보인다. 현장에 열이 가해졌을 가능성이 있다.")
        st.write("용의자들의 소지품을 다시 확인해 보자. 열을 낼 수 있는 물건을 가지고 있는 사람이 있을까?")
        st.caption("과학 개념: 고체의 열팽창")
        if st.button("증거 3 조사 완료", key="e3"):
            mark_found("rod")
            st.success("금속 막대의 변화를 기록했다.")

    st.divider()
    st.subheader("용의자 조사")
    suspect_cards()
    suspect_panel()
    st.divider()
    st.write(f"조사 완료 증거: **{len(st.session_state.found)} / 3**")
    st.progress(len(st.session_state.found) / 3)
    if len(st.session_state.found) == 3:
        if st.button("범인 수사하기", type="primary", use_container_width=True):
            go("accuse")
            st.rerun()
    else:
        st.info("세 가지 증거를 모두 조사하면 범인 수사가 가능해진다.")

def intro_page():
    st.title("CASE 307 : 사라진 연구 기록")
    show_image("laboratory.png", "사건이 발생한 연구실")
    st.markdown("""
    연구소 307호에서 중요한 연구 기록이 사라졌다.  
    사건이 발생한 시간, 연구실 근처에 있었던 사람은 단 세 명뿐이다.

    **세 명의 용의자와 현장에 남은 과학적 단서를 조사해 범인을 찾아내자.**
    """)
    st.subheader("용의자")
    suspect_cards()
    suspect_panel()
    if st.button("추리 시작하기", type="primary", use_container_width=True):
        go("investigate")
        st.rerun()

def accusation_page():
    st.title("🕵️ 최종 추리")
    st.write("모든 증거를 종합해 범인이라고 생각하는 사람을 선택하자.")
    st.info("잉크 비교 결과, 과학 문제의 숫자, 금속 막대가 길어진 원인을 함께 생각해 보자.")
    choice = st.radio("범인은 누구일까?", list(SUSPECTS.keys()), horizontal=True)
    if st.button("최종 지목", type="primary", use_container_width=True):
        st.session_state.accusation = choice
        if choice == "김도윤":
            go("success")
        else:
            go("failure")
        st.rerun()

def result_page(success):
    if success:
        st.title("🎉 수사 성공!")
        st.success("범인은 김도윤이었다!")
        show_image("kim_doyoon.png", "김도윤")
        st.write("메모의 잉크 번짐은 검은색 볼펜을 사용하는 두 사람과 유사했지만, 계산 결과 24라는 숫자가 나왔고 김도윤의 나이와 일치했다. 또한 보관함 근처의 금속 막대는 열팽창으로 길어졌을 가능성이 있으며, 김도윤의 소지품에는 라이터가 있었다.")
        st.write("세 가지 단서를 종합해 김도윤을 범인으로 지목할 수 있었다.")
    else:
        st.title("수사 실패")
        st.error(f"{st.session_state.accusation}을(를) 범인으로 지목했지만 정답이 아니다.")
        st.write("증거들을 다시 살펴보고 잉크 비교, 숫자 문제, 금속 막대의 열팽창을 함께 고려해 보자.")
    if st.button("처음으로 돌아가기", use_container_width=True):
        for key in ["found", "suspect_panel", "selected_suspect", "answer_age", "accusation"]:
            if key in st.session_state:
                del st.session_state[key]
        st.session_state.page = "home"
        st.rerun()

# Sidebar navigation and evidence notebook
with st.sidebar:
    st.title("CASE 307")
    st.caption("사라진 연구 기록")
    st.write(f"증거 수집: {len(st.session_state.found)}/3")
    if st.button("🗒️ 수사 메모", use_container_width=True):
        st.session_state.show_notebook = not st.session_state.get("show_notebook", False)
    if st.session_state.get("show_notebook", False):
        st.markdown("**용의자 정보**")
        for name, data in SUSPECTS.items():
            st.write(f"**{name} · {data['age']}세**")
            st.caption(", ".join(data["items"]))
        st.markdown("**확보한 증거**")
        labels = {"ink": "번진 메모지", "age": "숫자 문제", "rod": "길어진 금속 막대"}
        for key, label in labels.items():
            st.write(("✅ " if key in st.session_state.found else "⬜ ") + label)

if st.session_state.page == "home":
    show_image("hallway.png", "연구소 307호")
    st.title("CASE 307")
    st.subheader("사라진 연구 기록")
    st.write("작은 과학적 단서들을 모아 사건을 해결하라.")
    if st.button("게임 시작", type="primary", use_container_width=True):
        go("intro")
        st.rerun()
elif st.session_state.page == "intro":
    intro_page()
elif st.session_state.page == "investigate":
    evidence_page()
elif st.session_state.page == "accuse":
    accusation_page()
elif st.session_state.page == "success":
    result_page(True)
elif st.session_state.page == "failure":
    result_page(False)
