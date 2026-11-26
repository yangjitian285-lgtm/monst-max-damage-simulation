"""
モンスト 理論上の最大ダメージ 全4大系統 網羅シミュレーター v3
====================================================================================
モンストに存在する全4つのダメージ算出アーキタイプを漏れなく横並びで検証する完全版：
  [系統1] ★5 直殴り扱い割合SS（敵の現在HPベース）:
          河童(20%/MS), 成金婆マダム・ゼニー(20%/AW), ジョン万次郎(25%/鉱物L・サムライ), ヴィラン万次郎(20%)
          - 仕様準拠: 紋章不可(★5)・クリティカル不可・加撃無効・弱点ヒット時×0.4特殊補正
          - 弱点実効(クエ弱点×弱点大SS×0.4) < 1.0 のときは本体(弱点外)ヒットを自動選択
          - SS移動距離約1キャラ分制約による「壁ギミック踏める配置 vs 踏めない配置」を2分岐算出
  [系統2] ★6 非地雷・超高倍率直殴り（攻撃力ベース）:
          リンネ(六道武装之神巫: 4壁再走25倍) × カグヤ(2.25) × 大典太(2.0) × パンドラ(2.0)
          × ヒョーたん(睡眠初撃1.50) or ウィルオウィスプ(全hit 1.25)
  [系統3] ★6 地雷倍率必須・多段直殴り（攻撃力ベース）:
          ヤクモ(大荒神武装: 超MS-EL 3.0 × 壁ドン10倍) × カグヤorルナ × 周瑜or大典太 × パンドラ × ハムシル(1.25)
  [系統4] 友情コンボ極限特化（友情威力ベース・直殴り倍率非適用）:
          ヤクモ(巫女姫霊装: ルミナスレイ多本重ね) × 友撃EL(1.275) × フォンフォン(3T 1.5) × 友情クリ(3.0)
"""
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from monst_common import (
    MINE_QUEST_MULT,
    SAIKUTSU_Q,
    elem_factor,
    fmt_jp,
    mine_hit_factor,
    summarize,
    yakumo_hits_factor,
)


@dataclass(frozen=True)
class PercentMeleeUnit:
    name: str
    element: str
    ratio: float         # 0.20 or 0.25
    has_ms: bool = False # MS所持時、地雷1.5倍＋クエ地雷倍率が乗る
    killer_mult: float = 1.0
    note: str = ""


def calc_percent_melee(
    u: PercentMeleeUnit,
    boss_hp: float,
    elem_mult: float,
    direct_mult: float,
    weak_mult: float,
    weak_up_ss: float,
    atk_buff: float,
    def_down: float,
    sleep_first_hit: float,
    rage_mult: float,
    extra_gimmick_mult: float = 1.0,
    mine_quest_mult: float = 1.0,
    hit_weakpoint: Optional[bool] = None,
) -> Dict:
    """
    河童 / マダム・ゼニー / ジョン万次郎 系の厳密ダメージ計算。
    - 基礎攻撃力 = boss_hp * u.ratio (★5のため加撃無効・紋章不可・クリティカル不可)
    - 弱点ヒット時は弱点倍率に ×0.4 の特殊減衰がかかる。
      (weak_mult * weak_up_ss * 0.4) < 1.0 の場合は本体ヒット(1.0倍)の方が高くなる。
      hit_weakpoint=None(既定) なら高い方を自動選択、True/False で強制。
    - MSの1.5倍とクエ地雷倍率は「地雷のあるクエ(mine_quest_mult > 1.0)で地雷を所持している」時のみ。
    """
    base = boss_hp * u.ratio
    holds_mines = u.has_ms and mine_quest_mult > 1.0
    ms_ability = 1.5 if holds_mines else 1.0
    if not holds_mines:
        mine_quest_mult = 1.0

    weak_raw = weak_mult * weak_up_ss * 0.4
    if hit_weakpoint is None:
        weak_eff = max(weak_raw, 1.0)
    else:
        weak_eff = weak_raw if hit_weakpoint else 1.0
    dmg = (
        base
        * elem_mult
        * direct_mult
        * weak_eff
        * u.killer_mult
        * ms_ability
        * mine_quest_mult
        * atk_buff
        * def_down
        * sleep_first_hit
        * rage_mult
        * extra_gimmick_mult
    )
    return {
        "unit": u.name,
        "damage": math.floor(dmg),
        "weak_eff": weak_eff,
        "better_hit_body": weak_raw < 1.0,
    }


def main():
    lines: List[str] = []
    out: Dict = {}

    pct_units = [
        PercentMeleeUnit("河童(進化/★5/水/MS)", "水", 0.20, has_ms=True, note="地雷倍率クエ対応"),
        PercentMeleeUnit("成金婆 マダム・ゼニー(進化/★5/光/AW)", "光", 0.20, has_ms=False, note="ワープ対応"),
        PercentMeleeUnit("ジョン万次郎(進化/★5/光/キラーなし)", "光", 0.25, has_ms=False, note="割合25%最高"),
        PercentMeleeUnit("ジョン万次郎(鉱物キラーL 2.5倍刺さり)", "光", 0.25, has_ms=False, killer_mult=2.5, note="鉱物ボス特攻"),
        PercentMeleeUnit("ヴィラン・ジョン万次郎(進化/★5/火/AW反風)", "火", 0.20, has_ms=False, note="AW+反風"),
    ]

    # Common top support stack: カグヤ(2.25) × 大典太(2.0) × パンドラ(2.0) × ヒョーたん睡眠(1.5) × 大怒り(1.15)
    sup_no_weak = 2.25 * 2.0 * 1.50 * 1.15  # 10.35x (weak_up=2.0 applied separately)

    # -------------------------------------------------------------------------
    # 1. 全4大系統 直接比較（超究極ラヴェンツァ: ボスHP 96.7億 / 直殴り500×弱点30×赤壁30）
    # -------------------------------------------------------------------------
    lines.append("=" * 98)
    lines.append("1. 【全4大系統 直接対決】超究極ラヴェンツァ級 (闇ボス / HP=96.7億 / 直殴り500 × 弱点30 × 赤壁30 / 属性超絶2.99)")
    lines.append("   共通サポート: カグヤ(2.25) × 大典太(弱点大2.0) × パンドラ(防御2.0) × ヒョーたん(睡眠初撃1.5) × 大怒り(1.15)")
    lines.append("   属性: 光(万次郎/ゼニー)=有利2.99 / 闇(リンネ)・木(ヤクモ武装)=等倍1.0 / 友情ヤクモ霊装=有利2.99と仮定")
    lines.append("=" * 98)

    hp_lav = 9.67e9
    lav_elem = "闇"
    e_rinne = elem_factor("闇", lav_elem, "ultra")   # 1.0 (同属性)
    e_yakumo = elem_factor("木", lav_elem, "ultra")  # 1.0
    e_light = elem_factor("光", lav_elem, "ultra")   # 2.99
    # Rinne (6-star, 1hit crit). 1.2(ゲージ) × 1.2(超パワー型初撃)
    rinne_1hit = 53_400 * 1.2 * 1.2 * 1.5125 * (2.5 * 1.5 * 25.0) * 7.5 * (2.25 * 2.0 * 2.0 * 1.50 * 1.15) * e_rinne * (500 * 30 * 30)
    # Yakumo (6-star, 1hit crit)。ラヴェンツァに地雷は無いため超MS-EL(3.0)は乗らない
    yakumo_1hit = 38_916 * 1.2 * 1.5125 * (1.5 * 2.0 * 10.0) * 7.5 * (2.25 * 2.0 * 2.0 * 1.50 * 1.15) * e_yakumo * (500 * 30 * 30)
    # Friendship (ヤクモ霊装 ルミナスレイ: 直殴り倍率500倍・赤壁30倍は友情に乗らない! 弱点30倍×弱点大2.0×属性2.99×防御2.0×カグヤ2.25×フォンフォン1.5×友撃EL1.275×WB-M2.0×弱点キラーM2.0×友情ブースト1.5×友情クリ3.0×大怒り1.15)
    # 基礎威力(砲撃ルミナスレイ1本約120,000 × 6本重ね = 720,000想定)
    luminous_6 = 720_000 * 1.275 * 1.5 * 2.0 * 2.0 * 1.5125 * 2.25 * 2.0 * 2.0 * 1.5 * 3.0 * 1.15 * 2.99 * 30.0

    lav_results = [
        ("[系統1・赤壁踏める配置] ジョン万次郎(鉱物キラーL)※鉱物ボス時のみ", calc_percent_melee(pct_units[3], hp_lav, e_light, 500, 30, 2.0, 2.25, 2.0, 1.5, 1.15, 30.0)["damage"]),
        ("[系統1・赤壁踏める配置] ジョン万次郎(25%・汎用)", calc_percent_melee(pct_units[2], hp_lav, e_light, 500, 30, 2.0, 2.25, 2.0, 1.5, 1.15, 30.0)["damage"]),
        ("[系統1・赤壁踏める配置] 成金婆マダム・ゼニー(20%)", calc_percent_melee(pct_units[1], hp_lav, e_light, 500, 30, 2.0, 2.25, 2.0, 1.5, 1.15, 30.0)["damage"]),
        ("[系統2・非地雷★6頂点] リンネ(六道武装・1hitクリ)", math.floor(rinne_1hit)),
        ("[系統3・地雷★6頂点]   ヤクモ(大荒神武装・1hitクリ・地雷なし)", math.floor(yakumo_1hit)),
        ("[系統1・赤壁踏めない]   ジョン万次郎(25%・赤壁なし)", calc_percent_melee(pct_units[2], hp_lav, e_light, 500, 30, 2.0, 2.25, 2.0, 1.5, 1.15, 1.0)["damage"]),
        ("[系統1・赤壁踏めない]   マダム・ゼニー(20%・赤壁なし)", calc_percent_melee(pct_units[1], hp_lav, e_light, 500, 30, 2.0, 2.25, 2.0, 1.5, 1.15, 1.0)["damage"]),
        ("[系統4・友情コンボ極限] ヤクモ(霊装・ルミナスレイ6本)", math.floor(luminous_6)),
    ]
    lav_results.sort(key=lambda x: x[1], reverse=True)
    for rank, (label, val) in enumerate(lav_results, 1):
        lines.append(f"  {rank}位: {label:<46} | {fmt_jp(val):>12} (対リンネ {val/rinne_1hit:>6.2f}倍)")
    out["laventza_4archetypes"] = {k: v for k, v in lav_results}

    # -------------------------------------------------------------------------
    # 2. 厳密な「逆転ボスHP（損益分岐点）」一覧（系統1 vs 系統2・系統3）
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 98)
    lines.append("2. ★5割合直殴り(河童/ゼニー/万次郎) が ★6最強(リンネ/ヤクモ) を逆転するボスHP境界線")
    lines.append("   ※同クエスト倍率・同有利属性・同サポート(カグヤ/大典太/パンドラ/ヒョーたん)前提")
    lines.append("   ※リンネ比較は地雷なしクエ想定のため河童のMS1.5倍は乗せない（河童=ゼニーと同値）")
    lines.append("=" * 98)
    rinne_core = 53_400 * 1.2 * 1.2 * 1.5125 * (2.5 * 1.5 * 25.0) * 7.5
    yakumo_1hit_core = 38_916 * 1.2 * 1.5125 * (3.0 * 1.5 * 2.0 * 10.0) * 7.5
    # ヤクモ採掘場10hit(地雷4個・うち2クリ + 地雷切れ6hit・ハムシル1.25) vs 河童1hit(MS1.5・ヒョーたん1.5)
    y_10_eff = 38_916 * 1.2 * 1.5125 * (1.5 * 2.0 * 10.0) * yakumo_hits_factor(10, 2) * 1.25
    k_1_eff = 0.20 * 0.4 * 1.5 * 1.50  # per 1 HP

    be = {
        "vs リンネ1hitクリ (ジョン万次郎25%・キラーL)": rinne_core / (0.25 * 0.4 * 2.5),
        "vs リンネ1hitクリ (ジョン万次郎25%・汎用)": rinne_core / (0.25 * 0.4),
        "vs リンネ1hitクリ (河童/マダム・ゼニー20%)": rinne_core / (0.20 * 0.4),
        "vs ヤクモ1hitクリ (河童20%・MS地雷1.5倍・光採掘場)": (38_916 * 1.2 * 1.5125 * 90.0 * 7.5 * 1.25) / k_1_eff,
        "vs ヤクモ10hit(2クリ) (河童20%・MS地雷1.5倍・光採掘場)": y_10_eff / k_1_eff,
    }
    for k, hp_req in be.items():
        lines.append(f"  {k:<54}: 必要ボスHP > {fmt_jp(hp_req)}")
    out["break_even_boss_hp"] = be

    # -------------------------------------------------------------------------
    # 3. 弱点特殊補正(×0.4) の落とし穴：本体ヒット vs 弱点ヒット逆転判定
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 98)
    lines.append("3. 河童・ゼニー・万次郎 特有の罠：弱点×0.4補正による『本体 vs 弱点』逆転表")
    lines.append("=" * 98)
    for w_base, w_ss in [(1.0, 1.0), (1.0, 2.0), (3.0, 1.0), (3.0, 2.0), (9.0, 2.0), (30.0, 2.0)]:
        eff = w_base * w_ss * 0.4
        rec = "【本体(弱点外)を狙え!】" if eff < 1.0 else f"弱点狙い有利 (×{eff:.2f})"
        lines.append(f"  クエ弱点 {w_base:>4.1f}倍 × 弱点大SS {w_ss:>3.1f}倍 -> 弱点実効 = {eff:>5.2f}倍 | {rec}")

    # -------------------------------------------------------------------------
    # 4. 採掘場・難（光）ヤクモ10hit vs 河童1hit vs ヤクモ霊装ルミナスレイ（HP残量倍率のみ共通）
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 98)
    lines.append(f"4. 採掘場・難（光）想定（実測43兆較正の実効クエ倍率={SAIKUTSU_Q:,.0f}倍, ボスHP=3億〜100億）系統比較")
    lines.append("=" * 98)
    y_10_dmg = math.floor(38_916 * 1.2 * 1.0 * 1.5125 * 30.0 * yakumo_hits_factor(10, 2) * 2.25 * 2.0 * 2.0 * 1.25 * 1.15 * SAIKUTSU_Q)
    lines.append(f"  ヤクモ(大荒神武装・10hit 2クリ・ハムシル) : {fmt_jp(y_10_dmg)} (ボスHPに依存しない)")
    for hp_m in [3e8, 7.5e8, 1e9, 3e9, 10e9]:
        # 採掘場光: 木ヤクモ(1.0) vs 水河童(1.0)。クエ弱点倍率は q に含まれるため、河童側は 弱点大2.0 × 0.4 を掛ける
        k_dmg = math.floor(hp_m * 0.20 * 0.4 * 1.5 * 2.25 * 2.0 * 2.0 * 1.50 * 1.15 * SAIKUTSU_Q)
        win = "河童勝ち!" if k_dmg > y_10_dmg else "ヤクモ勝ち"
        lines.append(f"  河童(MS・1hit・ヒョーたん) [ボスHP={fmt_jp(hp_m):>7}] : {fmt_jp(k_dmg):>10} [{win}]")

    # -------------------------------------------------------------------------
    # 5. 実戦確率込み 10万回モンテカルロ・シミュレーション（N=100,000試行 × 全主要系統）
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 98)
    lines.append("5. 10万回モンテカルロ・シミュレーション（実戦ブレ・確率要素込み, N=100,000試行）")
    lines.append("=" * 98)
    rng = random.Random(20261126)
    N = 100_000

    # MC-A: ジョン万次郎(25%汎用) ＠ラヴェンツァ級(HP=96.7億)
    # 確率変数: 赤壁1触れ成立(p=0.30 -> 30x else 1x), パンドラ防御2.0倍(p=0.50), ヒョーたん睡眠(p=0.99), ボス残HP(95~100%), 怒り(1.10/1.15)
    mc_manj = []
    for _ in range(N):
        rem_hp = 9.67e9 * rng.uniform(0.95, 1.00)
        red_wall = 30.0 if rng.random() < 0.30 else 1.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.25 * (30.0 * 2.0 * 0.4) * 500.0 * red_wall * e_light * 2.25 * def_d * slp * rage
        mc_manj.append(int(d))

    # MC-B: リンネ(六道武装) ＠ラヴェンツァ級(45万倍)
    # 確率変数: 壁面数(2壁5x:15%, 3壁15x:35%, 4壁25x:50%), 赤壁維持(p=0.80), パンドラ2.0倍(p=0.50),
    #          ヒョーたん睡眠+雑魚乱打成功(p=0.89), 弱点貫通ヒット数(1..4), クリティカル(p=0.08/hit)
    mc_rinne = []
    base_r = 53_400 * 1.2 * e_rinne * 1.5125 * (2.5 * 1.5) * 2.25 * 2.0 * 500.0 * 30.0
    for _ in range(N):
        ss_w = rng.choices([5.0, 15.0, 25.0], weights=[15, 35, 50])[0]
        red_wall = 30.0 if rng.random() < 0.80 else 1.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp_ok = rng.random() < 0.89
        rage = 1.15 if rng.random() < 0.60 else 1.10
        hits = rng.choices([1, 2, 3, 4], weights=[25, 40, 25, 10])[0]
        tot = 0
        for h in range(1, hits + 1):
            sp = 1.2 if h == 1 else 1.0
            slp = 1.5 if (h == 1 and slp_ok) else 1.0
            cr = 7.5 if rng.random() < 0.08 else 1.0
            tot += int(base_r * ss_w * red_wall * def_d * rage * sp * slp * cr)
        mc_rinne.append(tot)

    # MC-C: 採掘場・難(光) ヤクモ武装(10hit変動, ハムシル1.25) vs 河童(MS, ヒョーたん1.5, ボスHP=10億)
    mc_yakumo_mine = []
    mc_kappa_mine = []
    base_y = 38_916 * 1.2 * 1.0 * 1.5125 * (1.5 * 2.0) * 2.25 * 2.0 * 1.25 * SAIKUTSU_Q
    for _ in range(N):
        # Yakumo
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        w = rng.randint(6, 14)
        hits = rng.choices(range(6, 16), weights=[4, 8, 12, 16, 18, 15, 11, 8, 5, 3])[0]
        tot_y = 0
        for h in range(hits):
            w += 1
            wd = min(10.0, 1.5 + 0.5 * w)
            ms = mine_hit_factor(h)  # 地雷所持中: MS-EL3.0 / 使い切り後: クエ地雷倍率を失う
            cr = 7.5 if rng.random() < 0.08 else 1.0
            tot_y += int(base_y * def_d * rage * wd * ms * cr)
        mc_yakumo_mine.append(tot_y)

        # Kappa (ボスHP=10億, 残HP 95~100%, 地雷所持率85%, パンドラ50%, ヒョーたん99%)
        rem_hp = 1.0e9 * rng.uniform(0.95, 1.00)
        ms_k = 1.5 if rng.random() < 0.85 else 1.0
        q_k = SAIKUTSU_Q if ms_k > 1.0 else SAIKUTSU_Q / MINE_QUEST_MULT  # 地雷未所持だと地雷倍率を失う
        def_k = 2.0 if rng.random() < 0.50 else 1.0
        slp_k = 1.5 if rng.random() < 0.99 else 1.0
        rage_k = 1.15 if rng.random() < 0.60 else 1.10
        mc_kappa_mine.append(int(rem_hp * 0.20 * 0.4 * ms_k * 2.25 * 2.0 * def_k * slp_k * rage_k * q_k))

    mc_summary = {
        "ラヴェンツァ級_ジョン万次郎(25%)": summarize(mc_manj),
        "ラヴェンツァ級_リンネ(六道武装)": summarize(mc_rinne),
        "採掘場光_河童(MS・ボスHP10億)": summarize(mc_kappa_mine),
        "採掘場光_ヤクモ(大荒神武装)": summarize(mc_yakumo_mine),
    }
    lines.append(f"\n{'対象 (N=100,000試行)':<34} | {'中央値 P50':>11} | {'上位5% P95':>11} | {'上位0.1% P99.9':>14} | {'10万回最大':>11}")
    lines.append("-" * 94)
    for label, st in mc_summary.items():
        lines.append(
            f"{label:<34} | {fmt_jp(st['P50']):>11} | {fmt_jp(st['P95']):>11} | "
            f"{fmt_jp(st['P99.9']):>14} | {fmt_jp(st['MAX']):>11}"
        )
    out["monte_carlo_100k"] = mc_summary

    report = "\n".join(lines)
    print(report)
    out_dir = Path(__file__).resolve().parent
    (out_dir / "ultimate_v3_report.txt").write_text(report, encoding="utf-8")
    (out_dir / "ultimate_v3_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[保存完了] {out_dir / 'ultimate_v3_report.txt'}")


if __name__ == "__main__":
    main()
