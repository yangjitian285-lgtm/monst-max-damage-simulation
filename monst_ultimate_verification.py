"""
モンスト 理論上の最大ダメージ 完全仕様準拠シミュレーター v2 (MSdamage.calc 全項目検算対応)
====================================================================================
v1 からの厳密修正・追加項目（作り込みの穴を完全に塞いだ仕様）：
  1. 1ヒット単位（hit-by-hit）の厳密計算:
     - 超パワー型初撃 (×1.20): 1ヒット目のみ適用（2ヒット目以降は×1.00）
     - 睡眠状態初撃   (×1.50): ボスへの1ヒット目のみ適用（ヒットした瞬間に起床し2ヒット目以降は×1.00）
     - 超MS-EL        (×3.00): 地雷所持数(最大4個)のヒット分のみ適用
  2. 紋章「守護獣の加勢・極 (×1.08)」の排他制約:
     - 守護獣スキルが『未使用でOK状態』のときのみ有効。守護獣を発動した瞬間に消滅（同時適用不可）。
  3. 守護獣「ヒョーたん (Lv10: 2T睡眠 → 初撃×1.50)」 vs 「戦型2T守護獣 (全hit ×1.25)」の厳密比較:
     - リンネSS(乱打→再走25倍)で「ボスへ直接乱打(睡眠が0.1倍乱打に吸われる)」vs
       「雑魚へ乱打→睡眠中ボス弱点へ25倍再走初撃(睡眠1.5×超パワー1.2×SS25倍が全乗せ)」の差分まで算出。
  4. 友情「パワーフィールド (直殴り×1.50)」の枠トレードオフ検証（2.0倍枠を潰す場合 vs 兼任枠）。
  5. MSdamage.calc にそのまま転記・検算できる「倍率内訳テーブル」を自動出力。
"""
import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple


def fmt_jp(n: float) -> str:
    if n >= 1e16:
        return f"{n / 1e16:,.3f}京"
    if n >= 1e12:
        return f"{n / 1e12:,.3f}兆"
    if n >= 1e8:
        return f"{n / 1e8:,.2f}億"
    return f"{n:,.0f}"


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


@dataclass(frozen=True)
class Unit:
    name: str
    element: str
    hit_type: str
    battle_type: str
    race: str
    is_shin: bool
    base_atk: int
    gauge: float
    atk_buff: float = 1.0
    weak_up: float = 1.0
    def_down: float = 1.0
    power_field: bool = False
    weak_expose: bool = False
    assist_mult: float = 1.0
    assist_cond: str = ""


@dataclass(frozen=True)
class Guardian:
    name: str
    all_hit_mult: float       # 全ヒットに乗る倍率 (ハムシル/ウィルオウィスプ=1.25, グリフォン=1.10, 未使用=1.0)
    first_hit_sleep: float    # 睡眠初撃倍率 (ヒョーたん=1.50, 他=1.0)
    used: bool                # 発動するか (Trueなら紋章「守護獣の加勢・極 1.08」は消滅)
    target_type: str = "ALL"  # "スピード", "パワー", "ALL"


def optimize_berries(party: List[Unit], attacker_idx: int = 0) -> Tuple[int, Dict[str, List[str]]]:
    atk = party[attacker_idx]
    cat_prio = {"race": 0, "battle": 1, "hit": 2}
    sorted_b = sorted(BERRIES_EL.items(), key=lambda kv: (-kv[1][1], cat_prio[kv[1][0]]))

    def match(u: Unit, cat: str) -> bool:
        return (
            (cat == "race" and u.race == atk.race)
            or (cat == "hit" and u.hit_type == atk.hit_type)
            or (cat == "battle" and u.battle_type == atk.battle_type)
        )

    elig = [(b, c, v, [i for i, u in enumerate(party) if match(u, c)]) for b, (c, v) in sorted_b]
    memo: Dict[Tuple[int, Tuple[int, ...]], Tuple[int, List[Tuple[int, str]]]] = {}

    def solve(idx: int, slots: Tuple[int, ...]):
        if idx == len(elig):
            return 0, []
        k = (idx, slots)
        if k in memo:
            return memo[k]
        b_name, _, val, es = elig[idx]
        bv, bp = solve(idx + 1, slots)
        for i in es:
            if slots[i] > 0:
                ns = list(slots)
                ns[i] -= 1
                sv, sp = solve(idx + 1, tuple(ns))
                if sv + val > bv:
                    bv, bp = sv + val, [(i, b_name)] + sp
        memo[k] = (bv, bp)
        return bv, bp

    best_add, path = solve(0, (3, 3, 3, 3))
    assign: Dict[str, List[str]] = {u.name: [] for u in party}
    for i, b in path:
        assign[party[i].name].append(b)
    return best_add, assign


def simulate_hits_exact(
    base_atk: int,
    add_el: int,
    spot_add: int,
    gauge: float,
    elem_mult: float,
    crest_elem: float,
    crest_weak: float,
    crest_boss: float,
    guardian: Guardian,
    passive_mult: float,
    ss_mult: float,
    atk_buff: float,
    weak_up: float,
    def_down: float,
    power_field_mult: float,
    rage_mult: float,
    quest_mult: float,
    n_hits: int,
    crit_hits: int,
    super_power_first_hit: bool = False,
    mine_count: int = 0,
    mine_mult: float = 3.0,
    sleep_wasted_on_randa: bool = False,
) -> Dict:
    """
    1ヒット単位で厳密にダメージを計算する（初撃限定倍率・地雷消費・守護獣加勢の排他を完全反映）。
    """
    # 排他制約: 守護獣を発動したら紋章「守護獣の加勢・極(1.08)」は必ず消滅
    crest_guardian_aid = 1.0 if guardian.used else 1.08
    crest_total = crest_elem * crest_weak * crest_boss * crest_guardian_aid

    atk_total = base_atk + add_el + spot_add
    common = (
        atk_total
        * gauge
        * elem_mult
        * crest_total
        * passive_mult
        * ss_mult
        * atk_buff
        * weak_up
        * def_down
        * power_field_mult
        * guardian.all_hit_mult
        * rage_mult
        * quest_mult
    )

    hit_damages: List[int] = []
    for h in range(1, n_hits + 1):
        m_hit = 1.0
        # 1ヒット目限定: 超パワー型初撃 (1.2x)
        if h == 1 and super_power_first_hit:
            m_hit *= 1.2
        # 1ヒット目限定: 睡眠初撃 (1.5x) ※乱打でボスを起こしていない場合のみ
        if h == 1 and guardian.first_hit_sleep > 1.0 and not sleep_wasted_on_randa:
            m_hit *= guardian.first_hit_sleep
        # 地雷所持数 (先頭 mine_count ヒットのみ)
        if mine_count > 0 and h <= mine_count:
            m_hit *= mine_mult
        # クリティカル (先頭 crit_hits ヒットに乗る上振れ想定)
        if h <= crit_hits:
            m_hit *= 7.5
        hit_damages.append(math.floor(common * m_hit))

    return {
        "atk_total": atk_total,
        "crest_total": crest_total,
        "crest_guardian_aid": crest_guardian_aid,
        "hit1": hit_damages[0] if hit_damages else 0,
        "total": sum(hit_damages),
        "hits": hit_damages,
    }


def main():
    lines: List[str] = []
    out_data: Dict = {}

    supports = [
        Unit("ルナ(獣神化)", "闇", "反射", "スピード", "神", False, 24_500, 1.2, atk_buff=2.0),
        Unit("カグヤ(恋の少女/真獣神化)", "光", "貫通", "砲撃", "亜人", True, 25_000, 1.2, atk_buff=2.25),
        Unit("大典太光世(獣神化・改)", "闇", "貫通", "バランス", "サムライ", False, 26_000, 1.2, weak_up=2.0),
        Unit("周瑜(獣神化・改)", "水", "反射", "砲撃", "サムライ", False, 22_000, 1.2, weak_up=2.0),
        Unit("パンドラ(獣神化・改)", "闇", "反射", "バランス", "亜人", False, 27_000, 1.2, def_down=2.0),
        Unit("ジャーム(反射/パワー)", "闇", "反射", "パワー", "幻妖", False, 29_000, 1.2, def_down=1.8),
        Unit("カマエル(パワーフィールド1.5)", "火", "貫通", "砲撃", "妖精", False, 24_000, 1.2, power_field=True),
        Unit("ジークフリート(真獣/PF1.5)", "闇", "反射", "バランス", "聖騎士", True, 28_000, 1.2, power_field=True),
    ]

    guardians_rinne = [
        Guardian("ヒョーたん(2T睡眠・初撃1.50倍)", all_hit_mult=1.0, first_hit_sleep=1.50, used=True),
        Guardian("ウィルオウィスプ(パワー型1.25倍・全hit)", all_hit_mult=1.25, first_hit_sleep=1.0, used=True, target_type="パワー"),
        Guardian("ゴリアテ(5T・1.15倍・全hit)", all_hit_mult=1.15, first_hit_sleep=1.0, used=True),
        Guardian("グリフォン(5T与ダメ1.10倍・全hit)", all_hit_mult=1.10, first_hit_sleep=1.0, used=True),
        Guardian("守護獣未使用＋紋章『守護獣の加勢・極(1.08倍)』", all_hit_mult=1.0, first_hit_sleep=1.0, used=False),
    ]

    guardians_yakumo = [
        Guardian("ハムシル(スピード型1.25倍・全hit)", all_hit_mult=1.25, first_hit_sleep=1.0, used=True, target_type="スピード"),
        Guardian("ヒョーたん(2T睡眠・初撃1.50倍)", all_hit_mult=1.0, first_hit_sleep=1.50, used=True),
        Guardian("グリフォン(5T与ダメ1.10倍・全hit)", all_hit_mult=1.10, first_hit_sleep=1.0, used=True),
        Guardian("守護獣未使用＋紋章『守護獣の加勢・極(1.08倍)』", all_hit_mult=1.0, first_hit_sleep=1.0, used=False),
    ]

    rinne = Unit("リンネ(六道武装之神巫)", "闇", "貫通", "パワー", "亜人", True, 36_000, 1.2)
    yakumo = Unit("ヤクモ(大荒神武装)", "木", "反射", "スピード", "聖騎士", False, 25_366, 1.2)

    # -------------------------------------------------------------------------
    # 1. リンネ軸（45万倍・属性超絶2.99倍）: 守護獣 × ヒット数 厳密1ヒット単位比較
    # -------------------------------------------------------------------------
    lines.append("=" * 96)
    lines.append("1. リンネ(六道武装) 1ヒット単位厳密シミュレーション [守護獣ヒョーたん(睡眠1.5) vs ウィルオウィスプ(1.25) vs 加勢(1.08)]")
    lines.append("   編成: リンネ / カグヤ(2.25) / 大典太(2.0) / パンドラ(2.0) | 加撃EL+15,400 + スポット+2,000 = 53,400")
    lines.append("=" * 96)

    rinne_party = [rinne, supports[1], supports[2], supports[4]]
    r_add, r_berries = optimize_berries(rinne_party, 0)

    lines.append(f"\n{'守護獣 / 紋章条件':<42} | {'1hit(1クリ)':>13} | {'3hit(1クリ)':>13} | {'5hit(1クリ)':>13} | {'10hit(2クリ)':>13}")
    lines.append("-" * 106)
    rinne_guardian_summary = {}
    for g in guardians_rinne:
        r1 = simulate_hits_exact(36_000, r_add, 2000, 1.2, 2.99, 1.25, 1.1, 1.1, g, 2.5 * 1.5, 25.0, 2.25, 2.0, 2.0, 1.0, 1.15, 450_000.0, 1, 1, True)
        r3 = simulate_hits_exact(36_000, r_add, 2000, 1.2, 2.99, 1.25, 1.1, 1.1, g, 2.5 * 1.5, 25.0, 2.25, 2.0, 2.0, 1.0, 1.15, 450_000.0, 3, 1, True)
        r5 = simulate_hits_exact(36_000, r_add, 2000, 1.2, 2.99, 1.25, 1.1, 1.1, g, 2.5 * 1.5, 25.0, 2.25, 2.0, 2.0, 1.0, 1.15, 450_000.0, 5, 1, True)
        r10 = simulate_hits_exact(36_000, r_add, 2000, 1.2, 2.99, 1.25, 1.1, 1.1, g, 2.5 * 1.5, 25.0, 2.25, 2.0, 2.0, 1.0, 1.15, 450_000.0, 10, 2, True)
        lines.append(f"{g.name:<42} | {fmt_jp(r1['total']):>13} | {fmt_jp(r3['total']):>13} | {fmt_jp(r5['total']):>13} | {fmt_jp(r10['total']):>13}")
        rinne_guardian_summary[g.name] = {"1hit": r1["total"], "3hit": r3["total"], "5hit": r5["total"], "10hit_2crit": r10["total"]}

    # Also show what happens if Hyotan sleep is wasted on boss Randa (0.1x)
    r1_wasted = simulate_hits_exact(36_000, r_add, 2000, 1.2, 2.99, 1.25, 1.1, 1.1, guardians_rinne[0], 2.5 * 1.5, 25.0, 2.25, 2.0, 2.0, 1.0, 1.15, 450_000.0, 1, 1, True, sleep_wasted_on_randa=True)
    lines.append(f"\n  [重要発見①] 雑魚に乱打→睡眠中ボス弱点へ25倍再走初撃(ヒョーたん): 1hitクリ = {fmt_jp(rinne_guardian_summary[guardians_rinne[0].name]['1hit'])}")
    lines.append(f"               ウィルオウィスプ(1.25倍)1hitクリ                       = {fmt_jp(rinne_guardian_summary[guardians_rinne[1].name]['1hit'])}")
    lines.append(f"               => 初撃クリ1発勝負〜5hit(1クリ)領域までは『ヒョーたん(睡眠1.5倍)』がウィルオウィスプを上回る!!")
    lines.append(f"               ※ただしボスへ直接乱打して睡眠を0.1倍乱打で起こしてしまうと {fmt_jp(r1_wasted['total'])} に激減(-33.3%)!")
    lines.append(f"  [重要発見②] 守護獣未使用＋紋章『守護獣の加勢・極(1.08倍)』は、守護獣発動(1.10〜1.50倍)と排他のため常に下位。")
    out_data["rinne_guardian_matrix"] = rinne_guardian_summary

    # -------------------------------------------------------------------------
    # 2. パワーフィールド(1.5倍)枠を含めた全探索 [C(8,3)=56通り]
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 96)
    lines.append("2. パワーフィールド(直殴り×1.5倍)を含む全組合せ再探索 [ヤクモ軸 & リンネ軸]")
    lines.append("=" * 96)

    for title, atk_u, elem_m, pass_m, ss_m, q_m, g_best, is_sp, mine_c in [
        ("ヤクモ軸 (採掘場・光 / 10hit中2クリ・地雷4個)", yakumo, 1.0, 1.5 * 2.0, 10.0, 5_000.0, guardians_yakumo[0], False, 4),
        ("リンネ軸 (ラヴェンツァ級45万倍 / 5hit中1クリ)", rinne, 2.99, 2.5 * 1.5, 25.0, 450_000.0, guardians_rinne[0], True, 0),
    ]:
        rows = []
        for combo in itertools.combinations(supports, 3):
            party = [atk_u] + list(combo)
            add_e, _ = optimize_berries(party, 0)
            ab = max(u.atk_buff for u in party)
            wu = max(u.weak_up for u in party)
            dd = max(u.def_down for u in party)
            pf = 1.5 if any(u.power_field for u in party) else 1.0
            n_h = 10 if "ヤクモ" in title else 5
            c_h = 2 if "ヤクモ" in title else 1
            sim = simulate_hits_exact(
                atk_u.base_atk, add_e, 2000, 1.2, elem_m, 1.25, 1.1, 1.1, g_best,
                pass_m, ss_m, ab, wu, dd, pf, 1.15, q_m, n_h, c_h, is_sp, mine_c
            )
            rows.append((sim["total"], sim["hit1"], add_e, pf, [u.name.split("(")[0] for u in party[1:]]))
        rows.sort(reverse=True)
        pf_best = next(r for r in rows if r[3] > 1.0)
        lines.append(f"\n[{title}]")
        lines.append(f"  1位 (最適)       : {' / '.join(rows[0][4]):<26} | 加撃+{rows[0][2]:,} | 総ダメ {fmt_jp(rows[0][0])}")
        lines.append(f"  PF採用時最高     : {' / '.join(pf_best[4]):<26} | 加撃+{pf_best[2]:,} | 総ダメ {fmt_jp(pf_best[0])} (1位比 {(pf_best[0]/rows[0][0]-1)*100:+.1f}%)")
        lines.append("  => 検証結果: パワーフィールド(1.5倍)単体採用は2.0倍枠を潰すため -25% 損をする。")
        lines.append("               ただし将来『2.0倍枠＋副友情PF(1.5)』兼任キャラが出た瞬間、総ダメが一律 1.5倍に跳ねる。")

    # -------------------------------------------------------------------------
    # 3. ヤクモ軸（採掘場・難光）守護獣別 厳密10hit比較
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 96)
    lines.append("3. ヤクモ(大荒神武装) 採掘場・難(光) 1ヒット単位厳密比較 [10hit(地雷4個・うち2クリ) vs 1hit(1クリ)]")
    lines.append("=" * 96)
    y_party_kaguya = [yakumo, supports[1], supports[2], supports[4]]
    y_party_luna = [yakumo, supports[0], supports[2], supports[4]]
    yk_add, _ = optimize_berries(y_party_kaguya, 0)
    yl_add, _ = optimize_berries(y_party_luna, 0)

    for g in guardians_yakumo:
        s10 = simulate_hits_exact(25_366, yk_add, 2000, 1.2, 1.0, 1.25, 1.1, 1.1, g, 1.5 * 2.0, 10.0, 2.25, 2.0, 2.0, 1.0, 1.15, 5_000.0, 10, 2, False, 4)
        s1 = simulate_hits_exact(25_366, yk_add, 2000, 1.2, 1.0, 1.25, 1.1, 1.1, g, 1.5 * 2.0, 10.0, 2.25, 2.0, 2.0, 1.0, 1.15, 5_000.0, 1, 1, False, 4)
        lines.append(f"  {g.name:<42} | 1hit(クリ): {fmt_jp(s1['total']):>10} | 10hit(2クリ): {fmt_jp(s10['total']):>10}")

    # -------------------------------------------------------------------------
    # 4. MSdamage.calc 検算用：完全パラメータ内訳表（1位：リンネ＋ヒョーたん初撃クリ）
    # -------------------------------------------------------------------------
    lines.append("\n" + "=" * 96)
    lines.append("4. MSdamage.calc 転記・検算用パラメータ内訳（リンネ1ヒット理論最大：雑魚乱打→睡眠ボス再走初撃）")
    lines.append("=" * 96)
    ms_check = [
        ("攻撃力 (素Lv120想定)", "36,000"),
        ("加撃量 (EL全9種+スポットメイン)", "+17,400 (合計 53,400)"),
        ("ゲージ成功", "×1.2"),
        ("超パワー型（初撃）", "×1.2 (1ヒット目のみ)"),
        ("睡眠（初撃・守護獣ヒョーたん）", "×1.5 (ボス1ヒット目のみ / 雑魚乱打必須)"),
        ("弱点キラーL", "×2.5"),
        ("パワーオーラ", "×1.5"),
        ("SS倍率 (4壁経由再走2段階目)", "×25.0"),
        ("バフ倍率 (カグヤSS2上限)", "×2.25"),
        ("紋章 (対光1.25 × 対弱1.10 × 対将1.10)", "×1.5125 (※守護獣使用のため加勢1.08はOFF)"),
        ("弱点効果アップ (大典太SS2)", "×2.0"),
        ("防御ダウン (パンドラSS2)", "×2.0"),
        ("大怒り", "×1.15"),
        ("クリティカル (ショットスキル)", "×7.5"),
        ("属性倍率 (闇→光・超絶アップ)", "×2.99"),
        ("クエスト固有倍率 (ラヴェンツァ級 500×30×30)", "×450,000"),
    ]
    for k, v in ms_check:
        lines.append(f"  {k:<44}: {v}")
    lines.append(f"  {'=> 1ヒット最終ダメージ':<44}: {fmt_jp(rinne_guardian_summary[guardians_rinne[0].name]['1hit'])}")

    report = "\n".join(lines)
    print(report)
    out_dir = Path(__file__).resolve().parent
    (out_dir / "ultimate_v2_report.txt").write_text(report, encoding="utf-8")
    (out_dir / "ultimate_v2_result.json").write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[保存完了] {out_dir / 'ultimate_v2_report.txt'}")


if __name__ == "__main__":
    main()
