"""
全スクリプト共通の定数・倍率ロジック。
ファイルごとに前提が食い違わないよう、属性倍率・採掘場の較正倍率・地雷消費後ヒットの扱いをここに集約する。
"""
from typing import Dict, List

INT64_MAX = (1 << 63) - 1  # ~922.3京（内部整数の上限。ゲーム内の表示・戦績上限は未確認）

# 唯一のラヴェンツァ実測値（クイーン＠超究極ラヴェンツァ）
USER_RECORD_LAVENTZA = 5_274_130_610_900

# --- 採掘場・難（光）の較正 -------------------------------------------------
# 実測: ヤクモ(大荒神武装)+ルナで 40〜46兆。中央値43兆を「10hit中 地雷4hit(うち2クリ)+非地雷6hit」とみなして較正する。
SAIKUTSU_RECORD = 43e12
YAKUMO_BASE_ATK = 25_366
# 実測時の加撃: ヤクモ自前 同族EL(+7,700) + ルナ 戦型EL(+3,850) = +11,550（README記載の構成）。
# ※実測時の実際の実構成は未確認。異なる場合はここだけ直せば全ファイルに反映される。
CAL_BASELINE_ADD = 11_550
# クエスト倍率のうち「地雷所持」による分（仮定）。地雷を使い切った後のヒットはこの分を失う。
MINE_QUEST_MULT = 10.0
MINES_HELD = 4  # 所持地雷数 = 超MS-EL(×3.0)とクエ地雷倍率が乗るヒット数


def fmt_jp(n: float) -> str:
    if n >= 1e20:
        return f"{n / 1e20:,.3f}垓"
    if n >= 1e16:
        return f"{n / 1e16:,.3f}京"
    if n >= 1e12:
        return f"{n / 1e12:,.3f}兆"
    if n >= 1e8:
        return f"{n / 1e8:,.2f}億"
    return f"{n:,.0f}"


def elem_factor(atk_elem: str, boss_elem: str, up_mode: str) -> float:
    """属性倍率。光⇔闇は相互有利、同属性は等倍。
    up_mode: 'normal'=1.333, '1.5'=1.5, 'super'=1.99, 'ultra'=2.99（有利時）。
    不利時の値は未検証（現状どのシナリオでも使っていない）。"""
    adv = {("火", "木"), ("水", "火"), ("木", "水"), ("光", "闇"), ("闇", "光")}
    dis = {("火", "水"), ("水", "木"), ("木", "火")}
    if (atk_elem, boss_elem) in adv:
        return {"normal": 4.0 / 3.0, "1.5": 1.5, "super": 1.99, "ultra": 2.99}[up_mode]
    if (atk_elem, boss_elem) in dis:
        return {"normal": 0.66, "1.5": 0.66, "super": 0.5, "ultra": 0.33}[up_mode]
    return 1.0


def mine_hit_factor(hit_index: int, mines: int = MINES_HELD, ms_el: float = 3.0) -> float:
    """採掘場で、クエ倍率 q（地雷所持込み）に対する h 番目(0始まり)のヒットの相対倍率。
    地雷所持中: 超MS-EL × 1.0(q満額) / 使い切り後: 1 / MINE_QUEST_MULT。"""
    if hit_index < mines:
        return ms_el
    return 1.0 / MINE_QUEST_MULT


def yakumo_hits_factor(total_hits: int = 10, crit_hits: int = 2, mines: int = MINES_HELD) -> float:
    """ヤクモの多段ヒット合計の相対倍率（クリは地雷所持中のヒットに乗ると仮定）。"""
    tot = 0.0
    crit_left = crit_hits
    for h in range(total_hits):
        f = mine_hit_factor(h, mines)
        if crit_left > 0 and h < mines:
            f *= 7.5
            crit_left -= 1
        tot += f
    return tot


def calibrate_saikutsu_q() -> float:
    """実測43兆から、採掘場・難（光）の実効クエスト倍率 q（地雷所持時・弱点込み）を逆算する。
    前提: ヤクモ+ルナ(攻撃2.0) / 弱点大なし / 防御ダウンなし / 守護獣なし / 怒り1.15 / 壁ドン10倍。"""
    unit = (
        (YAKUMO_BASE_ATK + CAL_BASELINE_ADD) * 1.2 * 1.0 * (1.25 * 1.10 * 1.10)
        * (1.5 * 2.0 * 10.0) * yakumo_hits_factor(10, 2) * 2.0 * 1.15
    )
    return SAIKUTSU_RECORD / unit


SAIKUTSU_Q = calibrate_saikutsu_q()


def summarize(arr: List[int]) -> Dict:
    arr.sort()
    n = len(arr)
    return {
        "mean": int(sum(arr) / n),
        "P50": arr[n // 2],
        "P95": arr[int(n * 0.95)],
        "P99.9": arr[int(n * 0.999)],
        "MAX": arr[-1],
    }
