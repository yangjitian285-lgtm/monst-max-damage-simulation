"""
モンスト 理論上の最大ダメージ 最適化・シミュレーション統合スクリプト
- 実行環境: Python 3 (標準ライブラリのみ・ローカル実行完結)
- 機能:
  1. 実測記録 (5,274,130,610,900 / クイーン＠超究極ラヴェンツァ) とモデル予測の乖離表示（セクション4）
  2. 4体パーティ全組合せ探索 + わくわくの実12枠(特級EL/L)厳密最適配置
  3. 採掘場・難（光）実測40〜46兆ベースラインからの倍率スケーリング予測（全セクションで同じ較正倍率を使用）
  4. 動的ボトルネック（壁ドン×地雷逆相関・クリティカル確率）込み10万回モンテカルロ検証
  5. ラヴェンツァ級（45万倍・属性超絶アップ2.99倍）理論No.1予測 & 整数境界値解析
"""
import itertools
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from monst_common import (
    CAL_BASELINE_ADD,
    INT64_MAX,
    SAIKUTSU_Q,
    USER_RECORD_LAVENTZA as USER_RECORD,
    YAKUMO_BASE_ATK,
    fmt_jp,
    mine_hit_factor,
)
# ※旧版の DISPLAY_CAP_12(999,999,999,999) は実測5.27兆(13桁)と矛盾するため削除。ゲーム内の表示・戦績上限は未確認。


@dataclass(frozen=True)
class Character:
    name: str
    role: str
    element: str
    hit_type: str
    battle_type: str
    race: str
    base_atk: int
    gauge: float
    self_mult: float
    has_daigourei: bool = False
    daigourei_mult: float = 1.0
    atk_buff: float = 1.0
    weak_up: float = 1.0
    def_down: float = 1.0
    def_down_prob: float = 1.0
    has_crit: bool = True


BERRIES_EL = {
    "同族・加撃EL": ("race", 3300),
    "同族・加撃速EL": ("race", 2200),
    "同族・加命撃EL": ("race", 2200),
    "撃種・加撃EL": ("hit", 1650),
    "撃種・加撃速EL": ("hit", 1100),
    "撃種・加命撃EL": ("hit", 1100),
    "戦型・加撃EL": ("battle", 1650),
    "戦型・加撃速EL": ("battle", 1100),
    "戦型・加命撃EL": ("battle", 1100),
}


def optimize_berries(party: List[Character], attacker_idx: int = 0, slots_per_unit: int = 3) -> Tuple[int, Dict[int, List[str]]]:
    atk_unit = party[attacker_idx]
    cat_prio = {"race": 0, "battle": 1, "hit": 2}
    sorted_berries = sorted(BERRIES_EL.items(), key=lambda kv: (-kv[1][1], cat_prio[kv[1][0]]))

    def can_apply(unit: Character, cat: str) -> bool:
        return (
            (cat == "race" and unit.race == atk_unit.race)
            or (cat == "hit" and unit.hit_type == atk_unit.hit_type)
            or (cat == "battle" and unit.battle_type == atk_unit.battle_type)
        )

    eligible = [(b, c, v, [i for i, u in enumerate(party) if can_apply(u, c)]) for b, (c, v) in sorted_berries]
    memo: Dict[Tuple[int, Tuple[int, ...]], Tuple[int, List[Tuple[int, str]]]] = {}

    def solve(idx: int, slots: Tuple[int, ...]) -> Tuple[int, List[Tuple[int, str]]]:
        if idx == len(eligible):
            return 0, []
        key = (idx, slots)
        if key in memo:
            return memo[key]
        b_name, _, val, elig = eligible[idx]
        best_v, best_path = solve(idx + 1, slots)
        for i in elig:
            if slots[i] > 0:
                nxt = list(slots)
                nxt[i] -= 1
                sv, sp = solve(idx + 1, tuple(nxt))
                if sv + val > best_v:
                    best_v = sv + val
                    best_path = [(i, b_name)] + sp
        memo[key] = (best_v, best_path)
        return best_v, best_path

    best_add, path = solve(0, tuple([slots_per_unit] * len(party)))
    assign: Dict[int, List[str]] = {i: [] for i in range(len(party))}
    for i, b in path:
        assign[i].append(b)
    return best_add, assign


def guardian_applies(scope: str, unit: Character, attacker: Character) -> bool:
    """守護獣の適用範囲: 'speed'=スピード型のみ(ハムシル) / 'self'=発動キャラのみ(ゴリアテ) / 'all'=全員(グリフォン)。"""
    if scope == "all":
        return True
    if scope == "speed":
        return unit.battle_type == "スピード"
    return unit is attacker


def evaluate_party(party: List[Character], guardian_mult: float, quest_mult: float = SAIKUTSU_Q, spot_add: int = 2000,
                   guardian_scope: str = "all") -> Dict:
    atk = party[0]
    add_el, berry_assign = optimize_berries(party, attacker_idx=0)
    base_total = atk.base_atk + add_el + spot_add

    atk_buff = max(u.atk_buff for u in party)
    weak_up = max(u.weak_up for u in party)
    def_down = max(u.def_down for u in party)
    # 防御ダウンの期待値（確率発動を考慮）。ランキングは理論値(def_down)で行い、期待値は併記のみ
    def_down_exp = max(1.0 + (u.def_down - 1.0) * u.def_down_prob for u in party)

    crest_mult = 1.25 * 1.10 * 1.10  # 対光極 × 対弱極 × 対将極
    elem_mult = 1.0  # 木(ヤクモ) vs 光(採掘場ボス) は属性等倍
    rage_mult = 1.15
    crit_mult = 7.5 if atk.has_crit else 1.0

    hit1_no_crit = (
        base_total * atk.gauge * elem_mult * crest_mult * atk.self_mult
        * atk_buff * weak_up * def_down * guardian_mult * rage_mult * quest_mult
    )
    hit1_crit = hit1_no_crit * crit_mult

    # 1ターン大号令合計（メイン: 地雷4hit中2クリ + 地雷切れ8hit、サブ: 6hit想定）
    # 地雷切れ後のヒットは超MS-ELもクエ地雷倍率も乗らない（1/MINE_QUEST_MULT）
    main_base = hit1_no_crit / 3.0
    main_turn = (2 * 3.0 * 7.5 + 2 * 3.0 + 8 * mine_hit_factor(4)) * main_base

    sub_turn = 0.0
    for idx in range(1, 4):
        u = party[idx]
        u_elem = 4.0 / 3.0 if u.element == "闇" else 1.0
        u_add = spot_add if u.element == atk.element else 0
        seen = set()
        for owner_i, blist in berry_assign.items():
            owner = party[owner_i]
            for b in blist:
                if b in seen:
                    continue
                cat, val = BERRIES_EL[b]
                if (
                    (cat == "race" and owner.race == u.race)
                    or (cat == "hit" and owner.hit_type == u.hit_type)
                    or (cat == "battle" and owner.battle_type == u.battle_type)
                ):
                    u_add += val
                    seen.add(b)
        g = guardian_mult if guardian_applies(guardian_scope, u, atk) else 1.0
        if "ヤクモ" in u.name:
            # MS持ち: 地雷4hit(MS-EL3.0・クエ地雷倍率あり) + 地雷切れ2hit
            u_unit = (u.base_atk + u_add) * u.gauge * 1.0 * 1.5 * 2.0 * atk.daigourei_mult * atk_buff * weak_up * def_down * g * rage_mult * quest_mult
            sub_turn += (4 * 3.0 + 2 * mine_hit_factor(4)) * u_unit
        else:
            # MSなし: 地雷を持てないのでクエ地雷倍率は乗らない
            u_unit = (u.base_atk + u_add) * u.gauge * u_elem * atk.daigourei_mult * atk_buff * weak_up * def_down * g * rage_mult * quest_mult
            sub_turn += 6 * mine_hit_factor(4) * u_unit

    return {
        "party": [u.name for u in party],
        "add_el": add_el,
        "base_total": base_total,
        "support_mult": atk_buff * weak_up * def_down * guardian_mult,
        "support_mult_expected": atk_buff * weak_up * def_down_exp * guardian_mult,
        "hit1_crit": hit1_crit,
        "turn_total": main_turn + sub_turn,
        "berry_assign": {party[i].name: blist for i, blist in berry_assign.items()},
    }


def run_all() -> Tuple[str, Dict]:
    lines: List[str] = []
    out_json: Dict = {}

    yakumo = Character("ヤクモ(大荒神武装)", "attacker", "木", "反射", "スピード", "聖騎士", 25_366, 1.2, 3.0 * 1.5 * 2.0 * 10.0, True, 1.5)
    supports = [
        Character("ルナ(獣神化)", "support", "闇", "反射", "スピード", "神", 24_500, 1.2, 1.0, atk_buff=2.0),
        # カグヤ: 属性・攻撃力は未確認のため等倍・仮値(大号令サブ火力のみに影響)
        Character("カグヤ(恋の少女)", "support", "不明", "貫通", "砲撃", "亜人", 25_000, 1.2, 1.0, atk_buff=2.25),
        Character("アンフェア(轟絶)", "support", "闇", "貫通", "パワー", "幻妖", 28_000, 1.2, 1.0, atk_buff=2.0),
        Character("周瑜(獣神化・改)", "support", "水", "反射", "砲撃", "サムライ", 22_000, 1.2, 1.0, weak_up=2.0),
        Character("まほろば(獣神化)", "support", "光", "反射", "砲撃", "神", 22_000, 1.2, 1.0, weak_up=2.0),
        Character("大典太光世(獣神化・改)", "support", "闇", "貫通", "バランス", "サムライ", 26_000, 1.2, 1.0, weak_up=2.0),
        Character("パンドラ(獣神化・改)", "support", "闇", "反射", "バランス", "亜人", 27_000, 1.2, 1.0, def_down=2.0, def_down_prob=0.5),
        Character("ジャーム(轟絶/キャラ)", "support", "闇", "反射", "パワー", "幻妖", 29_000, 1.2, 1.0, def_down=1.8, def_down_prob=1.0),
        Character("グングニルα(獣神化・改)", "support", "闇", "貫通", "バランス", "神", 25_000, 1.2, 1.0, def_down=1.65, def_down_prob=1.0),
        Character("ヤクモ(大荒神武装)[2体目]", "attacker", "木", "反射", "スピード", "聖騎士", 25_366, 1.2, 90.0, True, 1.5),
    ]

    lines.append("=" * 90)
    n_combo = len(list(itertools.combinations(supports, 3)))
    lines.append(f"1. 組合せ全探索：採掘場・難（光）ヤクモ軸 最適パーティランキング [全{n_combo}通り]")
    lines.append("   ※公式仕様準拠：SS発動ターンは守護獣同時発動不可のため、複数ターン継続守護獣のみ採用")
    lines.append("     - ハムシル(Lv10): スピード型パワー1.25倍・2ターン継続（ヤクモ1手前の非SSターンで発動）")
    lines.append("     - ゴリアテ(Lv10): 発動キャラパワー1.15倍・5ターン継続（1巡前のヤクモ非SSターンで発動）")
    lines.append("     - グリフォン(Lv10): 敵への与ダメ1.10倍・5ターン継続（恒常・任意の非SSターンで発動）")
    lines.append("=" * 90)
    ranking_all = {}
    lines.append(f"   ※採掘場の実効クエ倍率は実測43兆較正値 {SAIKUTSU_Q:,.0f}倍（全スクリプト共通）")
    for g_label, g_mult, g_scope in [("ハムシル(1.25倍・2T継続・スピード型最強)", 1.25, "speed"), ("ゴリアテ(1.15倍・5T継続)", 1.15, "self"), ("グリフォン(1.10倍・5T継続・恒常)", 1.10, "all")]:
        res_list = [evaluate_party([yakumo] + list(c), g_mult, guardian_scope=g_scope) for c in itertools.combinations(supports, 3)]
        res_list.sort(key=lambda r: r["turn_total"], reverse=True)
        ranking_all[g_label] = res_list[:5]
        lines.append(f"\n[{g_label}] TOP 5:")
        for rank, r in enumerate(res_list[:5], 1):
            p_str = " / ".join(r["party"])
            lines.append(f"  {rank}位: {p_str} | 加撃+{r['add_el']:,} | サポ{r['support_mult']:.2f}x(期待値{r['support_mult_expected']:.2f}x) | 1hit(クリ){fmt_jp(r['hit1_crit'])} | 1T計{fmt_jp(r['turn_total'])}")
        if g_mult == 1.25:
            lines.append("\n  [1位 わくわくの実12枠 最適割当]")
            for uname, blist in res_list[0]["berry_assign"].items():
                free = 3 - len(blist)
                free_s = f" + 自由枠{free}(速必殺EL推奨)" if free > 0 else ""
                lines.append(f"    - {uname}: {', '.join(blist) if blist else '加撃不要'}{free_s}")
    out_json["top_parties"] = ranking_all

    # 2P ルナ vs カグヤ 直接比較（ハムシル・大典太・パンドラ固定）
    by_name = {c.name: c for c in supports}
    fixed = [by_name["大典太光世(獣神化・改)"], by_name["パンドラ(獣神化・改)"]]
    r_luna = evaluate_party([yakumo, by_name["ルナ(獣神化)"]] + fixed, 1.25, guardian_scope="speed")
    r_kag = evaluate_party([yakumo, by_name["カグヤ(恋の少女)"]] + fixed, 1.25, guardian_scope="speed")
    lines.append("\n  [2P ルナ vs カグヤ（ハムシル/大典太/パンドラ固定）]")
    lines.append(f"    ルナ  : 加撃+{r_luna['add_el']:,} | 1hit(クリ){fmt_jp(r_luna['hit1_crit'])} | 1T計{fmt_jp(r_luna['turn_total'])}")
    lines.append(f"    カグヤ: 加撃+{r_kag['add_el']:,} | 1hit(クリ){fmt_jp(r_kag['hit1_crit'])} ({(r_kag['hit1_crit']/r_luna['hit1_crit']-1)*100:+.2f}%) | "
                 f"1T計{fmt_jp(r_kag['turn_total'])} ({(r_kag['turn_total']/r_luna['turn_total']-1)*100:+.2f}%)")
    lines.append("    ※カグヤはヤクモと種族・撃種・戦型が一致せず加撃実を持てないため、加撃が下がる代わりにバフ倍率が上がる")
    out_json["luna_vs_kaguya"] = {"luna": r_luna, "kaguya": r_kag}

    # 2. 実測40〜46兆ベースラインからの倍率スケーリング予測（SS併用可能守護獣のみ）
    r_add = (YAKUMO_BASE_ATK + 15_400 + 2_000) / (YAKUMO_BASE_ATK + CAL_BASELINE_ADD)
    m_stable = r_add * 2.0 * 1.8 * 1.10   # グリフォン1.10 × 弱点大2.0 × ジャーム1.8
    m_peak = r_add * 2.0 * 2.0 * 1.25     # ハムシル1.25 × 弱点大2.0 × パンドラ2.0
    lines.append("\n" + "=" * 90)
    lines.append("2. 採掘場・難（光）実測40〜46兆ベースライン（ヤクモ+ルナ）からの倍率スケーリング予測")
    lines.append("=" * 90)
    lines.append(f"  加撃強化比 (+{CAL_BASELINE_ADD:,} -> +15,400+スポット2,000): {r_add:.4f}倍")
    lines.append(f"  安定最大構成 (グリフォン1.10 × 弱点大2.0 × ジャーム1.8): {m_stable:.3f}倍 -> 約 {40*m_stable:.1f}兆 〜 {46*m_stable:.1f}兆")
    lines.append(f"  理論No.1構成 (ハムシル1.25 × 弱点大2.0 × パンドラ2.0)  : {m_peak:.3f}倍 -> 約 {40*m_peak:.1f}兆 〜 {46*m_peak:.1f}兆")
    out_json["scaling_projection_trillion"] = {
        "stable_min": round(40 * m_stable, 2),
        "stable_max": round(46 * m_stable, 2),
        "peak_min": round(40 * m_peak, 2),
        "peak_max": round(46 * m_peak, 2),
    }

    # 3. 10万回モンテカルロ・シミュレーション
    lines.append("\n" + "=" * 90)
    lines.append("3. モンテカルロ・シミュレーション（N=100,000試行・先壁ドン突入ルート・SS併用可守護獣）")
    lines.append("=" * 90)
    rng = random.Random(2026)
    base_y = 25_366 + 15_400 + 2_000
    fixed_y = 1.2 * 1.0 * (1.25 * 1.1 * 1.1) * 1.5 * 2.0 * 2.0 * 2.0 * 2.0 * SAIKUTSU_Q
    mc_out = {}
    for g_label, g_mult in [("ハムシル(1.25倍・2T継続)", 1.25), ("グリフォン(1.10倍・5T継続)", 1.10)]:
        totals = []
        for _ in range(100_000):
            w = rng.randint(6, 14)
            hits = rng.choices(range(6, 16), weights=[4, 8, 12, 16, 18, 15, 11, 8, 5, 3])[0]
            rage = rng.choices([1.05, 1.10, 1.15], weights=[0.2, 0.3, 0.5])[0]
            td = 0
            for h in range(hits):
                w += 1
                wd = min(10.0, 1.5 + 0.5 * w)
                ms = mine_hit_factor(h)  # 地雷切れ後はクエ地雷倍率を失う
                cr = 7.5 if rng.random() < 0.08 else 1.0
                td += int(base_y * fixed_y * g_mult * wd * ms * rage * cr)
            totals.append(td)
        totals.sort()
        mc_out[g_label] = {
            "P50": totals[50_000],
            "P95": totals[95_000],
            "P99.9": totals[99_900],
            "MAX": totals[-1],
        }
        lines.append(
            f"  [{g_label}] P50: {fmt_jp(totals[50_000])} | P95: {fmt_jp(totals[95_000])} | "
            f"P99.9: {fmt_jp(totals[99_900])} | 10万回最大: {fmt_jp(totals[-1])}"
        )
    out_json["monte_carlo"] = mc_out

    # 4. ラヴェンツァ級 (45万倍 × 属性超絶2.99 × 超バランス型の属性効果補正 = 4.62倍[要確認]) 理論No.1予測
    # SS併用可能な守護獣（例：バランス型ならゴリアテ1.15倍/グリフォン1.10倍、スピード型ならハムシル1.25倍）
    atk_u = 32_000 + 15_400 + 2_000
    d1_u = atk_u * 1.2 * 4.62 * (1.25 * 1.1 * 1.1) * 12.0 * 10.0 * (2.0 * 2.0 * 2.0 * 1.15) * 1.15 * 7.5 * 450_000.0
    d10_real = d1_u * 2 + (d1_u / 7.5) * 8
    d10_max = d1_u * 10
    lines.append("\n" + "=" * 90)
    lines.append("4. ラヴェンツァ級（45万倍・属性超絶2.99×超バランス補正=4.62倍[要確認]・SS併用可守護獣ゴリアテ1.15倍）理論No.1予測")
    lines.append("=" * 90)
    lines.append(f"  1ヒット理論最大（クリティカル） : {fmt_jp(d1_u)} (現記録5.27兆の {d1_u/USER_RECORD:,.1f}倍)")
    lines.append(f"  弱点10ヒット（2クリ＋8通常）    : {fmt_jp(d10_real)} (現記録5.27兆の {d10_real/USER_RECORD:,.1f}倍)")
    lines.append(f"  弱点10ヒット（全クリ理論極値）  : {fmt_jp(d10_max)} (64bit上限922京の {d10_max/INT64_MAX*100:.3f}%)")
    lines.append(f"  [妥当性チェック] 唯一の実測値 {fmt_jp(USER_RECORD)}（クイーン）に対しモデル1ヒットは {d1_u/USER_RECORD:,.0f}倍。")
    lines.append("     キャラ・編成が異なるため直接較正はできないが、この乖離は未説明。割合SS/倍率前提を訓練場で実測確認するまで")
    lines.append("     本セクションの数値は『全前提が成立した場合の上限』として扱うこと。")
    out_json["laventza_tier_projection"] = {
        "hit1_crit": d1_u,
        "hits10_2crit": d10_real,
        "hits10_allcrit": d10_max,
        "ratio_to_user_record": d1_u / USER_RECORD,
    }

    return "\n".join(lines), out_json


if __name__ == "__main__":
    report_txt, data = run_all()
    print(report_txt)
    out_dir = Path(__file__).resolve().parent
    (out_dir / "simulation_report.txt").write_text(report_txt, encoding="utf-8")
    (out_dir / "simulation_result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[保存完了] {out_dir / 'simulation_report.txt'}")
    print(f"[保存完了] {out_dir / 'simulation_result.json'}")
