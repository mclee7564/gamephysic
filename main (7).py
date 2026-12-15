"""로봇 제작 시뮬레이터 (Streamlit) — 최소 실행형 단일 파일.

기능
- 부품 카탈로그: 6종(몸통/프레임, 모터, 집게팔, 손(그리퍼), 센서, 배터리)의 입체 느낌 그림 + 스펙 + 설명
- 조립: 자리 9개(머리/몸통/왼쪽 팔/오른쪽 팔/왼쪽 다리/오른쪽 다리/배터리 자리/모터 자리/센서 자리)에 부품 배치
  * 드래그 앤 드롭: 브라우저 커스텀 컴포넌트(component/drag_canvas, @dnd-kit) 사용
  * 드래그 컴포넌트 로드/실행이 실패하거나 예외가 나면 클릭 대체 UI(자리 선택 → 부품 선택 → 놓기/비우기)로 자동 전환되며,
    조립 화면 상단에 안내 문구가 뜹니다.
- 시뮬레이션: 1틱 진행(에너지 소모, 작업 수 감소), 완료/오류 판정, KPI·표·로그
- 블루프린트: JSON 다운로드/업로드 + 검증(잘못된 입력은 오류 표시, 상태 유지)

실행
    pip install -r requirements.txt
    streamlit run main.py
"""
from __future__ import annotations

import json
import math
import os
import threading
from datetime import datetime, timezone
from typing import Any

import streamlit as st

try:
    from streamlit.components.v1 import declare_component
except Exception:  # pragma: no cover
    declare_component = None  # type: ignore


# ----------------------------------------------------------------------------
# 카탈로그 / 자리 / 규칙
# ----------------------------------------------------------------------------
PARTS_CATALOG: dict[str, dict[str, Any]] = {
    "frame": {
        "name": "몸통/프레임",
        "desc": "로봇의 몸체. 모든 부품이 붙는 기본 골격이고 소모 전력은 0입니다.",
        "specs": {"mass": 10.0, "power": 0.0},
    },
    "motor": {
        "name": "모터",
        "desc": "움직임을 만드는 구동 장치. 다리/몸통 회전 동력을 담당합니다.",
        "specs": {"mass": 4.0, "power": 3.0},
    },
    "arm": {
        "name": "집게팔",
        "desc": "물체를 집고 옮기는 팔. 소모 전력이 큰 편(7)이라 파워 예산이 넉넉해야 합니다.",
        "specs": {"mass": 8.0, "power": 7.0},
    },
    "gripper": {
        "name": "손(그리퍼)",
        "desc": "팔 끝에 붙어 물건을 집는 손. 팔이 있어야 실제 집기가 가능합니다.",
        "specs": {"mass": 5.0, "power": 5.0},
    },
    "vision": {
        "name": "센서",
        "desc": "물체/위치를 확인하는 센서. 판단과 위치 인식에 쓰입니다.",
        "specs": {"mass": 2.0, "power": 2.0},
    },
    "battery": {
        "name": "배터리",
        "desc": "에너지를 공급합니다. 누적 사용량이 용량(100)을 넘으면 상태가 오류가 됩니다.",
        "specs": {"mass": 6.0, "power": -1.0, "capacity": 100.0},
    },
}

PART_ORDER = ["frame", "motor", "arm", "gripper", "vision", "battery"]

SLOTS: list[dict[str, str]] = [
    {"slotId": "head", "label": "머리", "hint": "센서 자리"},
    {"slotId": "body", "label": "몸통", "hint": "프레임 자리"},
    {"slotId": "arm_l", "label": "왼쪽 팔", "hint": "집게팔/모터"},
    {"slotId": "arm_r", "label": "오른쪽 팔", "hint": "집게팔/모터"},
    {"slotId": "leg_l", "label": "왼쪽 다리", "hint": "모터"},
    {"slotId": "leg_r", "label": "오른쪽 다리", "hint": "모터"},
    {"slotId": "battery", "label": "배터리 자리", "hint": "배터리"},
    {"slotId": "motor", "label": "모터 자리", "hint": "모터"},
    {"slotId": "sensor", "label": "센서 자리", "hint": "센서"},
]
SLOT_BY_ID = {s["slotId"]: s for s in SLOTS}

# 시뮬레이션 규칙
ENERGY_BASE_PER_TICK = 2.0
ENERGY_PER_EXTRA_PART = 0.5
TASKS_PER_TICK = 1
MAX_PARTS_PER_ROBOT = 10
MAX_ROBOTS_PER_FLEET = 10
MAX_BLUEPRINT_BYTES = 512 * 1024
MAX_LOG = 300
VALID_STATES = ("idle", "running", "done", "error")
BLUEPRINT_VERSION = "1.0"

PRESETS: dict[str, tuple[str, dict[str, str], float, int]] = {
    "기본 (다리+모터+센서)": (
        "Alpha",
        {"head": "vision", "body": "frame", "arm_l": "arm", "arm_r": "arm",
         "leg_l": "motor", "leg_r": "motor", "battery": "battery",
         "motor": "motor", "sensor": "vision"},
        40.0,
        6,
    ),
    "가벼운 로봇 (손 추가)": (
        "Beta",
        {"head": "vision", "body": "frame", "arm_l": "arm", "arm_r": "gripper",
         "leg_l": "motor", "leg_r": "motor", "battery": "battery",
         "motor": "motor", "sensor": "vision"},
        30.0,
        4,
    ),
    "센서 중복 (협업용)": (
        "Gamma",
        {"head": "vision", "body": "frame", "arm_l": "arm", "arm_r": "arm",
         "leg_l": "motor", "leg_r": "motor", "battery": "battery",
         "motor": "motor", "sensor": "vision"},
        35.0,
        5,
    ),
}


class BlueprintError(Exception):
    """블루프린트 JSON이 유효하지 않을 때."""


# ----------------------------------------------------------------------------
# 검증 / 정규화
# ----------------------------------------------------------------------------
def _num(value: Any, field: str, default: float | None = None) -> float:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if default is None:
            raise BlueprintError(f"'{field}' 값이 비어 있습니다.")
        return float(default)
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise BlueprintError(f"'{field}' 값이 숫자가 아닙니다: {value!r}") from exc
    if math.isnan(out) or math.isinf(out):
        raise BlueprintError(f"'{field}' 값이 유효한 숫자가 아닙니다(NaN/Infinity).")
    return out


def _str(value: Any, field: str, default: str = "", max_len: int = 120) -> str:
    if value is None:
        return default
    text = str(value).strip()
    if len(text) > max_len:
        raise BlueprintError(f"'{field}' 값이 너무 깁니다(최대 {max_len}자).")
    return text or default


def _parse_placed(raw: Any) -> dict[str, str]:
    """자리→부품 매핑 검증."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise BlueprintError("'placed' 는 객체여야 합니다(예: {\"head\": \"vision\"}).")
    if len(raw) > MAX_PARTS_PER_ROBOT:
        raise BlueprintError(f"부품은 최대 {MAX_PARTS_PER_ROBOT}개입니다.")
    out: dict[str, str] = {}
    for slot_id, part_id in raw.items():
        slot_id = _str(slot_id, "slotId", max_len=40)
        if slot_id not in SLOT_BY_ID:
            raise BlueprintError(
                f"알 수 없는 자리입니다: '{slot_id}'. 사용 가능: {', '.join(s['slotId'] for s in SLOTS)}"
            )
        part_id = _str(part_id, f"placed[{slot_id}]", max_len=40)
        if part_id not in PARTS_CATALOG:
            raise BlueprintError(f"알 수 없는 부품입니다: '{part_id}'. 사용 가능: {', '.join(PART_ORDER)}")
        out[slot_id] = part_id
    return out


def _parse_robots(raw: Any) -> list[dict[str, Any]]:
    """fleet 배열 검증."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise BlueprintError("'fleet' 은 배열이어야 합니다.")
    if len(raw) > MAX_ROBOTS_PER_FLEET:
        raise BlueprintError(f"로봇은 최대 {MAX_ROBOTS_PER_FLEET}대입니다.")
    robots: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise BlueprintError(f"fleet[{idx}] 가 객체가 아닙니다.")
        rid = _str(entry.get("robot_id"), f"fleet[{idx}].robot_id", default=f"robot_{idx+1}", max_len=40)
        name = _str(entry.get("name"), f"fleet[{idx}].name", default=rid, max_len=60)
        placed = _parse_placed(entry.get("placed"))
        if not placed:
            raise BlueprintError(f"'{rid}' 로봇에 부품이 하나도 없습니다.")
        budget = _num(entry.get("power_budget", 20.0), f"fleet[{idx}].power_budget", default=20.0)
        if budget < 0:
            raise BlueprintError(f"'{rid}' 의 power_budget 은 0 이상이어야 합니다.")
        tasks = entry.get("tasks_remaining", entry.get("tasks", 1))
        if isinstance(tasks, bool) or not isinstance(tasks, (int, float)):
            raise BlueprintError(f"'{rid}' 의 tasks_remaining 이 숫자가 아닙니다.")
        tasks = int(tasks)
        if tasks < 0:
            raise BlueprintError(f"'{rid}' 의 tasks_remaining 은 0 이상이어야 합니다.")
        state = _str(entry.get("state", "idle"), f"fleet[{idx}].state", default="idle")
        if state not in VALID_STATES:
            raise BlueprintError(f"'{rid}' 의 state 가 올바르지 않습니다: '{state}'")
        energy_used = _num(entry.get("energy_used", 0.0), f"fleet[{idx}].energy_used", default=0.0)
        robots.append({
            "robot_id": rid,
            "name": name,
            "placed": placed,
            "power_budget": budget,
            "energy_used": energy_used,
            "tasks_remaining": tasks,
            "state": state,
        })
    return robots


def normalize_blueprint(raw: Any) -> dict[str, Any]:
    """외부/업로드 JSON을 검증·정규화."""
    if not isinstance(raw, dict):
        raise BlueprintError("최상위가 JSON 객체({...})가 아닙니다.")

    name = _str(raw.get("name"), "name", default="my_blueprint", max_len=120)
    robots = _parse_robots(raw.get("fleet"))
    if not robots:
        raise BlueprintError("'fleet' 에 로봇이 최소 1대 필요합니다.")

    global_cfg = raw.get("global", {})
    if global_cfg is None:
        global_cfg = {}
    if not isinstance(global_cfg, dict):
        raise BlueprintError("'global' 이 객체가 아닙니다.")
    tick = global_cfg.get("simulation_tick", 0)
    if isinstance(tick, bool) or not isinstance(tick, (int, float)):
        raise BlueprintError("global.simulation_tick 이 숫자가 아닙니다.")
    log = raw.get("log", [])
    if not isinstance(log, list):
        raise BlueprintError("'log' 는 배열이어야 합니다.")
    log_clean = [_str(x, f"log[{i}]", max_len=500) for i, x in enumerate(log)][-MAX_LOG:]

    return {
        "name": name,
        "version": str(raw.get("version", BLUEPRINT_VERSION))[:20],
        "fleet": robots,
        "global": {"simulation_tick": int(tick), "log": log_clean},
    }


# ----------------------------------------------------------------------------
# 계산
# ----------------------------------------------------------------------------
def mass_of(placed: dict[str, str]) -> float:
    return float(sum(PARTS_CATALOG[p]["specs"].get("mass", 0.0) for p in placed.values()))


def power_of(placed: dict[str, str]) -> float:
    """부품 소비 전력 합(배터리의 -1 포함)."""
    return float(sum(PARTS_CATALOG[p]["specs"].get("power", 0.0) for p in placed.values()))


def energy_per_tick(placed: dict[str, str]) -> float:
    """틱당 에너지 소모 = 2.0 + max(0, 부품수-1)*0.5."""
    return ENERGY_BASE_PER_TICK + max(0, len(placed) - 1) * ENERGY_PER_EXTRA_PART


def battery_capacity(placed: dict[str, str]) -> float | None:
    caps = [
        PARTS_CATALOG[p]["specs"]["capacity"]
        for p in placed.values()
        if "capacity" in PARTS_CATALOG[p]["specs"]
    ]
    return float(sum(caps)) if caps else None


def build_blueprint(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": state.get("blueprint_name", "my_blueprint"),
        "version": BLUEPRINT_VERSION,
        "global": {"simulation_tick": state.get("tick", 0), "log": state.get("log", [])[-MAX_LOG:]},
        "fleet": [
            {
                "robot_id": r["robot_id"],
                "name": r["name"],
                "placed": dict(r["placed"]),
                "power_budget": r["power_budget"],
                "energy_used": r["energy_used"],
                "tasks_remaining": r["tasks_remaining"],
                "state": r["state"],
            }
            for r in state["robots"]
        ],
    }


def default_state() -> dict[str, Any]:
    """기본 상태: 빈 로봇(이름/예산/작업 수만 지정, 부품 배치는 비어 있음).

    예전의 프리셋 배치를 기본값으로 두면 '이미 조립된 로봇'으로 보여서
    '드래그해서 조립' 화면과 맞지 않으므로, 시작은 빈 조립 상태로 둔다.
    """
    placed: dict[str, str] = {}
    budget, tasks = PRESETS["기본 (다리+모터+센서)"][2], PRESETS["기본 (다리+모터+센서)"][3]
    return {
        "blueprint_name": "my_blueprint",
        "tick": 0,
        "log": ["초기화되었습니다."],
        "robots": [{
            "robot_id": "robot_1",
            "name": "Alpha",
            "placed": dict(placed),
            "power_budget": budget,
            "energy_used": 0.0,
            "tasks_remaining": tasks,
            "state": "idle",
        }],
    }


def ensure_state() -> dict[str, Any]:
    if "state" not in st.session_state:
        st.session_state["state"] = default_state()
    st.session_state["undo"] = st.session_state.get("undo", [])
    st.session_state.setdefault("finished", False)
    return st.session_state["state"]


def add_log(state: dict[str, Any], message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
    state["log"].append(f"[{stamp}] {message}")
    if len(state["log"]) > MAX_LOG:
        del state["log"][: len(state["log"]) - MAX_LOG]


# ----------------------------------------------------------------------------
# 시뮬레이션
# ----------------------------------------------------------------------------
def step_simulation(state: dict[str, Any]) -> None:
    state["tick"] = state.get("tick", 0) + 1
    tick = state["tick"]
    errors: list[str] = []

    for robot in state["robots"]:
        placed = robot["placed"]
        if robot["state"] in ("done", "error"):
            continue
        draw = energy_per_tick(placed)
        robot["energy_used"] = round(robot["energy_used"] + draw, 6)

        cap = battery_capacity(placed)
        if cap is not None and robot["energy_used"] > cap:
            robot["state"] = "error"
            errors.append(f"{robot['name']}: 배터리 용량({cap:g}) 초과")
            continue

        if power_of(placed) > robot["power_budget"]:
            robot["state"] = "error"
            errors.append(f"{robot['name']}: 소비전력 {power_of(placed):g} > 예산 {robot['power_budget']:g}")
            continue

        robot["tasks_remaining"] = max(0, robot["tasks_remaining"] - TASKS_PER_TICK)
        if robot["tasks_remaining"] == 0:
            robot["state"] = "done"

    if errors:
        for robot in state["robots"]:
            if robot["state"] not in ("done", "error"):
                robot["state"] = "error"
        add_log(state, "실행 중 오류: " + " | ".join(errors))
    else:
        add_log(state, f"tick {tick} 완료 — " + ", ".join(
            f"{r['name']}:{r['tasks_remaining']}({r['state']})" for r in state["robots"]))


def run_simulation(state: dict[str, Any], ticks: int = 1) -> None:
    for _ in range(max(1, int(ticks))):
        if all(r["state"] in ("done", "error") for r in state["robots"]):
            add_log(state, "모든 로봇이 종료 상태여서 Run을 멈춥니다.")
            break
        step_simulation(state)


# ----------------------------------------------------------------------------
# SVG 부품 그림 (입체 느낌: 바닥 그림자 + 상단 하이라이트)
# ----------------------------------------------------------------------------
COLORS = {
    "frame": "#5B6B7C", "motor": "#37474F", "arm": "#2E7D32",
    "gripper": "#1565C0", "vision": "#6A1B9A", "battery": "#E65100",
}


def part_svg(part_id: str, size: int = 72) -> str:
    color = COLORS.get(part_id, "#455A64")
    s = size
    if part_id == "frame":
        body = (f'<rect x="{s*0.12}" y="{s*0.34}" width="{s*0.76}" height="{s*0.46}" rx="7" fill="{color}"/>'
                f'<rect x="{s*0.12}" y="{s*0.34}" width="{s*0.76}" height="{s*0.16}" rx="6" fill="#ffffff" opacity="0.18"/>')
    elif part_id == "motor":
        body = (f'<circle cx="{s/2}" cy="{s*0.54}" r="{s*0.3}" fill="{color}"/>'
                f'<circle cx="{s/2}" cy="{s*0.54}" r="{s*0.13}" fill="#ffffff" opacity="0.9"/>'
                f'<rect x="{s/2-3}" y="{s*0.12}" width="6" height="12" rx="2" fill="{color}"/>')
    elif part_id == "arm":
        body = (f'<rect x="{s/2-4}" y="{s*0.18}" width="8" height="{s*0.58}" rx="4" fill="{color}"/>'
                f'<circle cx="{s/2}" cy="{s*0.22}" r="7" fill="{color}"/>')
    elif part_id == "gripper":
        body = (f'<rect x="{s/2-4}" y="{s*0.2}" width="8" height="14" rx="3" fill="{color}"/>'
                f'<path d="M {s/2-14} {s*0.46} q 6 12 14 2 q 8 -10 14 -2" fill="none" stroke="{color}" '
                f'stroke-width="4" stroke-linecap="round"/>')
    elif part_id == "vision":
        body = (f'<rect x="{s*0.14}" y="{s*0.22}" width="{s*0.72}" height="{s*0.6}" rx="9" fill="{color}"/>'
                f'<circle cx="{s/2}" cy="{s*0.5}" r="{s*0.19}" fill="#ffffff" opacity="0.9"/>')
    else:  # battery
        body = (f'<rect x="{s*0.18}" y="{s*0.34}" width="{s*0.64}" height="{s*0.46}" rx="7" fill="{color}"/>'
                f'<rect x="{s/2-4}" y="{s*0.16}" width="8" height="12" rx="2" fill="{color}"/>')

    return (f'<svg width="{s}" height="{s}" viewBox="0 0 {s} {s}">'
            f'<ellipse cx="{s/2}" cy="{s*0.94}" rx="{s*0.3}" ry="{s*0.06}" fill="#000000" opacity="0.14"/>'
            f"{body}</svg>")


def part_card(part_id: str, size: int = 84) -> None:
    info = PARTS_CATALOG[part_id]
    specs = info["specs"]
    bits = []
    if "mass" in specs:
        bits.append(f"질량 {specs['mass']:g}")
    if "power" in specs:
        bits.append(f"전력 {specs['power']:g}")
    if "capacity" in specs:
        bits.append(f"용량 {specs['capacity']:g}")
    st.markdown(
        f'<div style="text-align:center; padding:6px; border:1px solid #d8dee6; border-radius:10px; background:#ffffff;">'
        f'<div style="font-size:{size}px; line-height:1;">{part_svg(part_id, size)}</div>'
        f'<div style="font-size:12px; font-weight:600; margin-top:2px;">{info["name"]}</div>'
        f'<div style="font-size:10px; color:#5b6b7c;">{" · ".join(bits)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# 드래그 조립(커스텀) + 클릭 대체
# ----------------------------------------------------------------------------
def _component_dir() -> str | None:
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "component", "drag_canvas"),
        os.path.join(here, "drag_canvas"),
        os.path.join(os.getcwd(), "component", "drag_canvas"),
        os.path.join(os.getcwd(), "drag_canvas"),
    ]
    # 실행 위치와 무관하게 파일 기준으로 다시 찾는다(상위 폴더에도 둔 경우를 포함).
    for base in (here, os.path.dirname(here)):
        candidates.append(os.path.join(base, "component", "drag_canvas"))
        candidates.append(os.path.join(base, "drag_canvas"))
    for candidate in candidates:
        index = os.path.join(candidate, "index.html")
        if os.path.isfile(index) and os.path.getsize(index) > 0:
            return candidate
    return None


def _component_problem() -> str:
    """드래그 화면이 뜨지 않는 이유를 사람에게 보여줄 문구로 반환."""
    problems: list[str] = []
    if declare_component is None:
        problems.append("Streamlit의 컴포넌트 선언 기능(declare_component)을 불러오지 못했습니다.")
    if _COMPONENT_DIR is None:
        problems.append(
            "component/drag_canvas 폴더(index.html 포함)를 찾지 못했습니다. "
            "main.py와 같은 위치에 이 폴더가 있어야 합니다."
        )
    if not problems:
        problems.append("컴포넌트 선언은 됐지만 화면에서 오류가 났거나, 선언은 성공했는데 컴포넌트가 비었습니다.")
    return " / ".join(problems)


def _check_component_env() -> None:
    """드래그 화면이 안 뜰 때 원인을 콘솔에 남겨 로그에 찍히게 한다."""
    print(f"[drag_canvas] component_dir={_COMPONENT_DIR!r} tried={_COMPONENT_TRIED} comp={_COMPONENT!r}")
    try:
        print("[drag_canvas] index.html size:", os.path.getsize(os.path.join(_COMPONENT_DIR, "index.html")) if _COMPONENT_DIR else None)
    except OSError:
        pass
    # 선언이 실패한 경우엔 _do_load_component 안에서 이미 예외를 삼켰으므로,
    # 여기서는 어떤 값이 저장됐는지만 남긴다(로그 확인용).
    if _COMPONENT is None:
        print("[drag_canvas] 선언 결과가 None 입니다. declare_component 또는 경로/버전을 확인하세요.")


_COMPONENT_DIR = _component_dir()
_COMPONENT: Any = None
_COMPONENT_TRIED = False


_COMPONENT_LOCK = threading.Lock()


def _load_component(force: bool = False) -> Any:
    """드래그 캔버스 컴포넌트 로드. 실패하면 None(클릭 대체 UI)."""
    global _COMPONENT, _COMPONENT_TRIED, _COMPONENT_DIR
    # 선언은 세션 락 밖에서 해야 결과가 반환된다(세션 락 안이면 드래그 값이 안 옴).
    return _do_load_component(force)


def _do_load_component(force: bool = False) -> Any:
    """실제 선언 호출(세션 락 밖). force=True면 이미 실패한 선언을 다시 시도한다."""
    global _COMPONENT, _COMPONENT_TRIED, _COMPONENT_DIR
    if _COMPONENT_TRIED and not force:
        return _COMPONENT
    _COMPONENT_TRIED = True
    if declare_component is None:
        _COMPONENT = None
        return None
    _COMPONENT_DIR = _component_dir() or _COMPONENT_DIR
    if _COMPONENT_DIR is None:
        _COMPONENT = None
        return None
    try:
        _COMPONENT = declare_component("drag_canvas", path=_COMPONENT_DIR)
    except Exception:
        _COMPONENT = None
    return _COMPONENT


def _component_component(force_retry: bool = False) -> Any:
    """드래그 캔버스 컴포넌트를 로드해 반환. 실패/미설치면 None.
    force_retry=True면 이미 실패한 선언을 다시 시도한다(사이드바 ‘다시 시도’용).

    선언은 세션당 1회가 제약이 아니라, 매 렌더마다 다시 선언하면 이전 위젯 상태와
    어긋날 수 있어 실패했을 때만 재시도한다."""

    comp = globals().get("_COMPONENT")
    tried = globals().get("_COMPONENT_TRIED", False)
    if comp is None and (force_retry or not tried):
        try:
            _load_component(force=force_retry)
        except Exception as exc:  # noqa: BLE001
            print("[drag_canvas] 컴포넌트 선언 실패:", exc)
        comp = globals().get("_COMPONENT")
    return comp


def drag_assembly(placed: dict[str, str], key: str, label: str = "") -> dict[str, str]:
    """드래그 조립 UI. 실패/로드 불가면 클릭 대체 UI로 넘어간다."""
    _check_component_env()
    comp = _component_component()
    if comp is None:
        st.session_state["component_broken"] = True
        st.session_state["component_problem"] = _component_problem()
        return click_assembly(placed, key)

    # 3) 드래그 캔버스
    try:
        slots = [{"slotId": s["slotId"], "label": s["label"]} for s in SLOTS]
        result = comp(
            placed=placed,
            slots=slots,
            label=label,
            key=f"{key}_drag",
            default=None,
        )
    except Exception as exc:  # noqa: BLE001
        # 예외: 클릭 대체 UI로 안전하게 (원인 문구는 배너에 표시)
        st.session_state["component_broken"] = True
        st.session_state["component_problem"] = f"컴포넌트를 실행하는 중 오류가 났습니다: {exc}"
        return click_assembly(placed, key)

    # 4) 결과 반영: dict면 자리→부품 매핑, None/빈 값이면 기존 배치 유지
    if isinstance(result, dict):
        return {k: v for k, v in result.items() if k in SLOT_BY_ID}
    return dict(placed)


def click_assembly(placed: dict[str, str], key: str) -> dict[str, str]:
    """컴포넌트 로드 실패 시의 대체 UI: 자리 선택 + 부품 선택 + 놓기/떼기."""
    out = dict(placed)
    slot_ids = [s["slotId"] for s in SLOTS]
    labels = {s["slotId"]: f"{s['label']} — {s['hint']}" for s in SLOTS}

    c_slot, c_part, c_put, c_clear = st.columns([3, 3, 1, 1])
    with c_slot:
        slot_id = st.selectbox(
            "자리 선택", slot_ids,
            format_func=lambda k: f"{labels[k]}  (현재: "
            f"{PARTS_CATALOG[out[k]]['name'] if k in out else '비어 있음'})",
            key=f"{key}_slot",
        )
    st.caption(f"선택한 자리: {labels[slot_id]} / 현재 부품: "
               f"{PARTS_CATALOG[out[slot_id]]['name'] if slot_id in out else '비어 있음'}")
    with c_part:
        part_id = st.selectbox(
            "부품 선택", PART_ORDER,
            format_func=lambda k: PARTS_CATALOG[k]["name"],
            key=f"{key}_part",
        )
    with c_put:
        if st.button("이 자리에 놓기", key=f"{key}_put"):
            out[slot_id] = part_id  # 같은 부품이면 교체, 다른 자리 부품은 그 자리에 그대로 유지
    with c_clear:
        if st.button("비우기", key=f"{key}_remove"):
            out.pop(slot_id, None)
    return out


# ----------------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------------
def render_catalog() -> None:
    """왼쪽 위 ⓘ 설명 버튼/패널 + 아래쪽 부품 바."""
    st.subheader("부품")
    st.caption("왼쪽 위 ⓘ 버튼으로 부품 설명을 보고, 아래 바에서 부품을 골라 가운데 빈 공간으로 끌어다 놓으세요.")

    _, head_btn = st.columns([6, 1], vertical_alignment="center")
    with head_btn:
        if st.button("ⓘ 부품 설명", key="catalog_toggle", use_container_width=True):
            st.session_state["catalog_open"] = not st.session_state.get("catalog_open", False)

    if st.session_state.get("catalog_open"):
        with st.container(border=True):
            c_parts, c_close = st.columns([8, 1])
            with c_parts:
                st.markdown("**부품 설명**")
                chosen = st.radio(
                    "부품 선택",
                    PART_ORDER,
                    format_func=lambda k: PARTS_CATALOG[k]["name"],
                    horizontal=True,
                    key="catalog_radio",
                )
            with c_close:
                st.write("")
                if st.button("닫기", key="catalog_close"):
                    st.session_state["catalog_open"] = False
                    st.rerun()

            info = PARTS_CATALOG[chosen]
            specs = info["specs"]
            st.markdown(f"### {info['name']}")
            st.write(info["desc"])
            extra = f" | 배터리 용량 {specs['capacity']:g}" if "capacity" in specs else ""
            st.caption(f"질량 {specs.get('mass', 0):g} | 소비전력 {specs.get('power', 0):g}{extra}")

    st.markdown("**부품 바 (아래)**")
    bar_cols = st.columns(len(PART_ORDER))
    for i, part_id in enumerate(PART_ORDER):
        with bar_cols[i]:
            part_card(part_id)


def render_assembly(state: dict[str, Any]) -> None:
    # 드래그 컴포넌트는 첫 조립 렌더에서 한 번만 선언된다(사이드바 '다시 시도' 제외).
    if _component_component() is None:
        st.session_state["component_broken"] = True
    else:
        st.session_state.pop("component_broken", None)
    st.subheader("로봇 조립")
    st.caption(
        "왼쪽 위 ⓘ 버튼으로 부품 설명을 보고, 아래 부품 바에서 부품을 골라 가운데 빈 공간에 끌어다 놓으면 그 자리에 고정됩니다. "
        "놓을 때마다 부품을 다시 골라야 하므로, 같은 부품을 다시 놓으려면 팔레트에서 같은 부품을 다시 선택해 끌면 됩니다."
    )
    robot = state["robots"][0]
    c1, c2 = st.columns([2, 1])
    with c1:
        new_name = st.text_input("이름", value=robot["name"], key="robot_name")
        if new_name != robot["name"]:
            robot["name"] = new_name[:60]
    with c2:
        new_budget = st.number_input(
            "파워 예산", min_value=0.0, max_value=1000.0,
            value=float(robot["power_budget"]), step=0.5, key="robot_budget",
        )
        if new_budget != robot["power_budget"]:
            robot["power_budget"] = float(new_budget)

    st.caption("로봇은 한 대씩 조립합니다. 부품 바에서 부품을 하나 골라 아래 빈 칸으로 끌어다 놓으면 그 자리에 고정됩니다. 같은 부품을 다시 놓으려면 팔레트에서 같은 부품을 다시 선택해 끌면 됩니다.")
    st.caption("빈 조립 상태에서 다시 놓으려면 아래/비우기 대신 사이드바의 `↺ 초기 상태`로 로봇을 비우고 다시 끌면 됩니다.")
    if st.session_state.get("component_broken"):
        st.error("드래그 화면을 만들 수 없어 클릭 방식으로 표시됩니다.")
        st.write(f"이유: {st.session_state.get('component_problem', '원인을 알 수 없습니다.')}")
        st.caption("위/아래에서 자리를 고르고 부품을 고른 뒤 ‘놓기’를 누르면 그 자리에 고정됩니다. "
                   "이 메시지가 뜨면 드래그가 되지 않는 것이고, 클릭으로도 조립은 됩니다.")
        with st.expander("해결해 보기"):
            st.write("1) `main.py` 옆에 `component/drag_canvas/index.html` 파일이 있는지 확인")
            st.write("2) 같은 폴더에서 `streamlit run main.py` 재실행(서버 재시작이 필요할 수 있음)")
            st.write("3) 안 되면 이 화면 문구와 브라우저 콘솔(F12) 오류를 알려주세요")
            if st.button("지금 다시 시도", key="btn_retry_inline"):
                _load_component(force=True)
                st.session_state.pop("component_broken", None)
                st.session_state.pop("component_problem", None)
                st.rerun()
    new_placed = drag_assembly(robot["placed"], key="drag_0", label="로봇 조립 구역 — 빈 칸으로 드래그해 놓기")
    if new_placed != robot["placed"]:
        robot["placed"] = new_placed
        add_log(state, f"{robot['name']}: 부품 배치 변경")


def render_simulation(state: dict[str, Any]) -> None:
    st.subheader("3. 시뮬레이션 실행 / 결과")
    # 우측 상단 작은 버튼: 완성 / 되돌리기 / 초기화
    done_all = all(r["state"] == "done" for r in state["robots"])
    _, c_done, c_undo, c_reset = st.columns([4, 1, 1, 1])
    with c_done:
        if st.button("✅ 완성", key="btn_done", disabled=not done_all, use_container_width=True):
            st.session_state["finished"] = True
            st.rerun()
    with c_undo:
        if st.button("↩️ 되돌리기", key="btn_undo", use_container_width=True):
            if state.get("undo"):
                state["robots"] = state["undo"].pop()
                st.session_state["finished"] = False
                st.rerun()
            else:
                st.info("되돌릴 기록이 없습니다.")
    with c_reset:
        if st.button("🗑️ 초기화", key="btn_reset", use_container_width=True):
            st.session_state["state"] = default_state()
            st.session_state["undo"] = []
            st.session_state["finished"] = False
            st.session_state["catalog_open"] = False
            st.rerun()

    if st.session_state.get("finished"):
        st.success("✅ 완성되었습니다. 필요하면 '↩️ 되돌리기'로 편집할 수 있습니다.")

    c_run, c_step, c_ticks = st.columns([2, 2, 1])
    ticks = c_ticks.number_input("틱", min_value=1, max_value=200, value=1, step=1)
    if c_run.button("▶ Run", use_container_width=True, type="primary"):
        state.setdefault("undo", []).append({"robots": [dict(r) for r in state["robots"]]})
        run_simulation(state, ticks=int(ticks))
        st.rerun()
    if c_step.button("⏭ Step", use_container_width=True):
        state.setdefault("undo", []).append({"robots": [dict(r) for r in state["robots"]]})
        step_simulation(state)
        st.rerun()

    total_energy = sum(r["energy_used"] for r in state["robots"])
    remaining = sum(r["tasks_remaining"] for r in state["robots"])
    done = sum(1 for r in state["robots"] if r["state"] == "done")
    error = sum(1 for r in state["robots"] if r["state"] == "error")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("틱", state.get("tick", 0))
    c2.metric("총 에너지 사용", f"{total_energy:g}")
    c3.metric("남은 작업", remaining)
    c4.metric("완료 / 오류", f"{done} / {error}")

    rows = [{
        "로봇": r["name"],
        "부품 수": len(r["placed"]),
        "배치": ", ".join(f"{SLOT_BY_ID[k]['label']}:{PARTS_CATALOG[v]['name']}" for k, v in r["placed"].items()),
        "예산": r["power_budget"],
        "에너지": r["energy_used"],
        "틱당": energy_per_tick(r["placed"]),
        "남은 작업": r["tasks_remaining"],
        "상태": r["state"],
    } for r in state["robots"]]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    with st.expander("로그 보기", expanded=False):
        for line in reversed(state["log"][-50:]):
            st.write(line)


def render_blueprint_io(state: dict[str, Any]) -> None:
    st.subheader("4. 블루프린트 저장 / 불러오기")
    payload = json.dumps(build_blueprint(state), ensure_ascii=False, indent=2)

    c1, c2 = st.columns([1, 1])
    with c1:
        st.download_button(
            "⬇️ JSON 다운로드",
            data=payload.encode("utf-8"),
            file_name=f"{state.get('blueprint_name', 'blueprint')}.json",
            mime="application/json",
            use_container_width=True,
        )
    with c2:
        uploaded = st.file_uploader("JSON 업로드", type=["json"], key="blueprint_upload")
        if uploaded is not None:
            if uploaded.size > MAX_BLUEPRINT_BYTES:
                st.error(f"파일이 너무 큽니다(최대 {MAX_BLUEPRINT_BYTES // 1024}KB).")
            else:
                try:
                    normalized = normalize_blueprint(json.loads(uploaded.getvalue().decode("utf-8")))
                    st.session_state["state"] = {
                        "blueprint_name": normalized["name"],
                        "tick": normalized["global"]["simulation_tick"],
                        "log": normalized["global"]["log"] or ["블루프린트 로드 완료"],
                        "robots": normalized["fleet"],
                    }
                    st.success("블루프린트를 불러왔습니다.")
                    st.rerun()
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    st.error(f"JSON 파싱 실패: {exc}")
                except BlueprintError as exc:
                    st.error(f"블루프린트 검증 실패: {exc}")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"불러오기 중 알 수 없는 오류: {exc}")

    with st.expander("현재 블루프린트 JSON 보기"):
        st.code(payload, language="json")


def main() -> None:
    st.set_page_config(page_title="로봇 제작 시뮬레이터", page_icon="🤖", layout="wide")
    st.title("🤖 로봇 제작 시뮬레이터")
    st.caption(
        "왼쪽 위 ⓘ 버튼으로 부품 설명을 보고, 아래 부품 바에서 부품을 골라 가운데 빈 공간에 끌어다 놓으면 조립됩니다. 완료 후 Run/Step으로 시뮬레이션합니다."
    )

    state = ensure_state()

    # 완성 처리: 모든 로봇이 done이면 상단이 '완성' 상태를 보여줌
    with st.sidebar:
        st.header("설정")
        preset = st.selectbox("프리셋", ["직접 조립"] + list(PRESETS.keys()))
        if st.button("프리셋 적용", use_container_width=True):
            if preset != "직접 조립":
                name, placed, budget, tasks = PRESETS[preset]
                st.session_state["state"] = {
                    "blueprint_name": f"preset_{preset[:12]}",
                    "tick": 0,
                    "log": [f"프리셋 적용: {preset}"],
                    "robots": [{
                        "robot_id": "robot_1",
                        "name": name,
                        "placed": dict(placed),
                        "power_budget": budget,
                        "energy_used": 0.0,
                        "tasks_remaining": tasks,
                        "state": "idle",
                    }],
                }
                st.rerun()
        st.divider()
        if st.button("⚙️ 드래그 컴포넌트 다시 시도", use_container_width=True):
            _load_component(force=True)
            st.session_state.pop("component_broken", None)
            st.session_state.pop("component_problem", None)
            st.rerun()
        if st.button("↺ 초기 상태로", use_container_width=True):
            st.session_state["state"] = default_state()
            st.rerun()
        st.caption("상태는 브라우저 세션에만 저장됩니다.")

    render_catalog()
    st.divider()
    render_assembly(state)
    st.divider()
    render_simulation(state)
    st.divider()
    render_blueprint_io(state)


if __name__ == "__main__":
    main()
