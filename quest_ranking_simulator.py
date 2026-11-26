"""
モンスト 最大ダメージ「実在5大クエスト × 全最強キャラ」横断ランキング・シミュレーター
====================================================================================
各クエストの『実際の属性相性・ボス1ゲージHP・固有ギミック制約・実/紋章可否・移動距離制約』を
すべて厳密に反映し、全組み合わせを N=100,000回 モンテカルロで横並び検証する。

対象クエスト（カテゴリ別）:
  [常設・訓練場] 1. 轟絶「ジャーム」ボス3 (火属性 / HP 63億 / 属性超絶2.99 / 弱点6倍 / PCW赤)
  [常設・訓練場] 2. 轟絶「ヴィーラ(究極)」 (木属性 / HP 1.2億 / 属性1.5 / 弱点6倍 / ボス直殴0.5 / 被ダメUP)
  [定期開催]     3. 破界の星墓「アアルの星墓」 (光属性 / 属性超絶2.99 / 弱点9倍 / CBW最大8壁≒256倍)
  [定期開催]     4. 真獣神玉「採掘場・難(光)」 (光属性 / HP残量×地雷倍率 / 実測40〜46兆ベースライン準拠)
  [期間限定歴代] 5. 超究極「ラヴェンツァ」 (闇属性 / HP 96.7億 / 属性超絶2.99 / 直殴500×弱点30×赤壁30)
  ※黎絶「フォーサー」(実・紋章禁止 / 敵ふれ1+20n) は未実装（今後の追加候補）
"""
import json
import random
from pathlib import Path
from typing import Dict, List

from monst_common import MINE_QUEST_MULT, SAIKUTSU_Q, elem_factor, fmt_jp, mine_hit_factor, summarize


def run_quest_simulations(N: int = 100_000):
    rng = random.Random(20261126)
    results: List[Dict] = []

    # =========================================================================
    # QUEST 1: [常設・訓練場] 轟絶「ジャーム」ボス3
    # 火属性 / ボス3 HP=63億 / 属性超絶2.99 / 弱点6倍 / PCW赤Lv3(仮定代表20倍) / 直殴り1倍基準
    # → 水属性の「河童(20%)」が属性超絶2.99倍の完全有利! 黄壁待機→壁1触れ赤Lv3→ボス3弱点!
    # =========================================================================
    # 1A: 河童(水・20%・有利2.99)
    arr = []
    for _ in range(N):
        rem_hp = 6.3e9 * rng.uniform(0.95, 1.0)
        pcw = 20.0 if rng.random() < 0.45 else 3.0  # 45%で黄→赤Lv3成功(配置厳選想定), 失敗時黄Lv2(3倍)
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        # 弱点6倍×大典太2.0×河童弱点補正0.4 = 4.8倍
        d = rem_hp * 0.20 * elem_factor("水", "火", "ultra") * (6.0 * 2.0 * 0.4) * pcw * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "常設・訓練場", "quest": "轟絶ジャーム(ボス3/HP63億)", "unit": "河童(水/20%/有利2.99)", **summarize(arr)})

    # 1B: ジョン万次郎(光・25%・等倍1.0)
    arr = []
    for _ in range(N):
        rem_hp = 6.3e9 * rng.uniform(0.95, 1.0)
        pcw = 20.0 if rng.random() < 0.45 else 3.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.25 * elem_factor("光", "火", "ultra") * (6.0 * 2.0 * 0.4) * pcw * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "常設・訓練場", "quest": "轟絶ジャーム(ボス3/HP63億)", "unit": "ジョン万次郎(光/25%/等倍)", **summarize(arr)})

    # 1C: リンネ(闇・等倍1.0・4壁25倍)
    arr = []
    base_r_germ = 53_400 * 1.2 * elem_factor("闇", "火", "ultra") * 1.5125 * (2.5 * 1.5) * 2.25 * (6.0 * 2.0)
    for _ in range(N):
        ss_w = rng.choices([5.0, 15.0, 25.0], weights=[15, 35, 50])[0]
        pcw = 20.0 if rng.random() < 0.80 else 3.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp_ok = rng.random() < 0.89
        rage = 1.15 if rng.random() < 0.60 else 1.10
        hits = rng.choices([1, 2, 3, 4], weights=[25, 40, 25, 10])[0]
        tot = 0
        for h in range(1, hits + 1):
            sp = 1.2 if h == 1 else 1.0
            slp = 1.5 if (h == 1 and slp_ok) else 1.0
            cr = 7.5 if rng.random() < 0.08 else 1.0
            tot += int(base_r_germ * ss_w * pcw * def_d * rage * sp * slp * cr)
        arr.append(tot)
    results.append({"cat": "常設・訓練場", "quest": "轟絶ジャーム(ボス3/HP63億)", "unit": "リンネ(闇/等倍/4壁25倍)", **summarize(arr)})

    # =========================================================================
    # QUEST 2: [定期開催・リンネ専用本命] 破界の星墓「アアルの星墓」
    # 光属性 / 属性超絶2.99 / 全弱点9倍 / CBW最大8壁(256倍) / 実・紋章OK / ボスHP想定40億
    # ※河童・万次郎は移動1キャラ分なのでCBW 0〜1壁(約2倍)止まり、リンネは4〜8壁踏める!
    # =========================================================================
    # 2A: リンネ(闇・有利2.99・CBW最大8壁256倍＋SS4壁25倍)
    arr = []
    base_r_aaru = 53_400 * 1.2 * elem_factor("闇", "光", "ultra") * 1.5125 * (2.5 * 1.5) * 2.25 * (9.0 * 2.0)
    for _ in range(N):
        # CBW wall counts (4..8 walls -> 2^4=16 .. 2^8=256)
        cbw_w = rng.choices([4, 5, 6, 7, 8], weights=[10, 20, 30, 25, 15])[0]
        cbw_m = float(2 ** cbw_w)
        ss_w = 25.0  # CBW4壁以上を経由する前提なのでSSも4壁再走25倍
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp_ok = rng.random() < 0.89
        rage = 1.15 if rng.random() < 0.60 else 1.10
        hits = rng.choices([1, 2, 3], weights=[35, 45, 20])[0]
        tot = 0
        for h in range(1, hits + 1):
            sp = 1.2 if h == 1 else 1.0
            slp = 1.5 if (h == 1 and slp_ok) else 1.0
            cr = 7.5 if rng.random() < 0.08 else 1.0
            tot += int(base_r_aaru * cbw_m * ss_w * def_d * rage * sp * slp * cr)
        arr.append(tot)
    results.append({"cat": "定期開催", "quest": "破界の星墓・アアル(光/CBW8壁)", "unit": "リンネ(闇/有利2.99/8壁+SS25)", **summarize(arr)})

    # 2B: ジョン万次郎(光・等倍・CBW最大1壁2倍止まり・HP40億想定)
    arr = []
    for _ in range(N):
        rem_hp = 4.0e9 * rng.uniform(0.95, 1.0)
        cbw_m = 2.0 if rng.random() < 0.50 else 1.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.25 * 1.0 * (9.0 * 2.0 * 0.4) * cbw_m * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "定期開催", "quest": "破界の星墓・アアル(光/CBW1壁)", "unit": "ジョン万次郎(移動制限でCBW不可)", **summarize(arr)})

    # =========================================================================
    # QUEST 3: [定期開催・地雷倍率本命] 真獣神玉「採掘場・難(光)」
    # 実測ベースライン(ヤクモ+ルナ単独で40〜46兆)に較正した実効クエスト倍率（monst_common.calibrate_saikutsu_q）。
    # 10hit = 地雷所持4hit(うち2クリ) + 地雷切れ6hit(クエ地雷倍率なし) として逆算。
    # =========================================================================
    q_saikutsu_cal = SAIKUTSU_Q

    # 3A: ヤクモ(武装) フル構成 (カグヤ2.25 / 大典太2.0 / パンドラ2.0 / ハムシル1.25)
    arr = []
    base_y_s = 38_916 * 1.2 * 1.0 * 1.5125 * (1.5 * 2.0) * 2.25 * 2.0 * 1.25 * q_saikutsu_cal
    for _ in range(N):
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        w = rng.randint(6, 14)
        hits = rng.choices(range(6, 16), weights=[4, 8, 12, 16, 18, 15, 11, 8, 5, 3])[0]
        tot = 0
        for h in range(hits):
            w += 1
            wd = min(10.0, 1.5 + 0.5 * w)
            ms = mine_hit_factor(h)  # 地雷切れ後はクエ地雷倍率を失う
            cr = 7.5 if rng.random() < 0.08 else 1.0
            tot += int(base_y_s * def_d * rage * wd * ms * cr)
        arr.append(tot)
    results.append({"cat": "定期開催", "quest": "採掘場・難(光)[実測43兆較正]", "unit": "ヤクモ(武装/超MS-EL/ハムシル)", **summarize(arr)})

    # 3B: 河童(水・MS・20%・ヒョーたん1.5) ＠採掘場・難(光)[ボスHP仮定10億]
    # Note: q_saikutsu_cal includes quest's weakpoint mult; Kappa gets ×0.4 weakpoint reduction & MS 1.5x
    arr = []
    for _ in range(N):
        rem_hp = 1.0e9 * rng.uniform(0.95, 1.0)
        ms_ok = rng.random() < 0.85
        ms_m = 1.5 if ms_ok else 1.0
        q_eff = q_saikutsu_cal if ms_ok else (q_saikutsu_cal / MINE_QUEST_MULT)
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.20 * 0.4 * ms_m * 2.25 * 2.0 * def_d * slp * rage * q_eff
        arr.append(int(d))
    results.append({"cat": "定期開催", "quest": "採掘場・難(光)[実測較正/HP10億]", "unit": "河童(水/MS/20%/ヒョーたん)", **summarize(arr)})

    # =========================================================================
    # QUEST 4: [常設・訓練場] 轟絶「ヴィーラ(究極)」
    # 木属性 / 1ゲージHP約1.2億 / 属性1.5 / ボス直殴0.5倍 / 弱点6倍 / 被ダメ攻撃UP(最大約40倍)
    # =========================================================================
    arr = []
    for _ in range(N):
        rem_hp = 1.2e8 * rng.uniform(0.95, 1.0)
        dmg_up = rng.uniform(15.0, 40.0)
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.20 * elem_factor("火", "木", "1.5") * 0.5 * (6.0 * 2.0 * 0.4) * dmg_up * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "常設・訓練場", "quest": "轟絶ヴィーラ(究極/HP1.2億)", "unit": "ヴィラン万次郎(火/有利1.5)", **summarize(arr)})

    # =========================================================================
    # QUEST 5: [期間限定・歴代最高] 超究極「ラヴェンツァ」
    # 闇属性 / HP=96.7億 / 属性超絶2.99 / 直殴500 × 弱点30 × 赤壁30
    # ※闇ボスなので 光属性のジョン万次郎(25%)・マダムゼニー(20%)が有利2.99倍! 闇のリンネは等倍1.0倍!
    # =========================================================================
    # 5A: ジョン万次郎(光・有利2.99・25%)
    arr = []
    for _ in range(N):
        rem_hp = 9.67e9 * rng.uniform(0.95, 1.0)
        red_wall = 30.0 if rng.random() < 0.30 else 1.0
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.25 * elem_factor("光", "闇", "ultra") * 500.0 * (30.0 * 2.0 * 0.4) * red_wall * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "期間限定・歴代", "quest": "超究極ラヴェンツァ(闇/HP96.7億)", "unit": "ジョン万次郎(光/有利2.99/25%)", **summarize(arr)})

    # 5B: 成金婆マダム・ゼニー(光・有利2.99・AW対応・20%)
    arr = []
    for _ in range(N):
        rem_hp = 9.67e9 * rng.uniform(0.95, 1.0)
        red_wall = 30.0 if rng.random() < 0.35 else 1.0  # AW対応で配置やや有利
        def_d = 2.0 if rng.random() < 0.50 else 1.0
        slp = 1.5 if rng.random() < 0.99 else 1.0
        rage = 1.15 if rng.random() < 0.60 else 1.10
        d = rem_hp * 0.20 * elem_factor("光", "闇", "ultra") * 500.0 * (30.0 * 2.0 * 0.4) * red_wall * 2.25 * def_d * slp * rage
        arr.append(int(d))
    results.append({"cat": "期間限定・歴代", "quest": "超究極ラヴェンツァ(闇/HP96.7億)", "unit": "マダム・ゼニー(光/AW/有利2.99)", **summarize(arr)})

    # 5C: リンネ(闇・等倍1.0・4壁25倍)
    arr = []
    base_r_lav = 53_400 * 1.2 * elem_factor("闇", "闇", "ultra") * 1.5125 * (2.5 * 1.5) * 2.25 * (30.0 * 2.0) * 500.0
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
            tot += int(base_r_lav * ss_w * red_wall * def_d * rage * sp * slp * cr)
        arr.append(tot)
    results.append({"cat": "期間限定・歴代", "quest": "超究極ラヴェンツァ(闇/HP96.7億)", "unit": "リンネ(闇/等倍/4壁25倍)", **summarize(arr)})

    # Sort overall by P99.9 descending
    results.sort(key=lambda r: r["P99.9"], reverse=True)

    lines = [
        "=" * 116,
        f"モンスト 最大ダメージ『実在クエスト × 最強キャラ』横断ランキング（N={N:,}試行 モンテカルロ）",
        f"※採掘場・難(光)は実測43兆ベースラインへ厳密較正 (実効クエ倍率={q_saikutsu_cal:,.0f}倍)",
        "=" * 116,
        f"{'順位':>3} | {'区分':<12} | {'クエスト':<30} | {'最適キャラ':<28} | {'中央値 P50':>11} | {'上位0.1% P99.9':>13} | {'10万回最大':>11}",
        "-" * 126,
    ]
    for i, r in enumerate(results, 1):
        lines.append(
            f"{i:>3} | {r['cat']:<12} | {r['quest']:<30} | {r['unit']:<28} | "
            f"{fmt_jp(r['P50']):>11} | {fmt_jp(r['P99.9']):>13} | {fmt_jp(r['MAX']):>11}"
        )

    report = "\n".join(lines)
    print(report)

    out_dir = Path(__file__).resolve().parent
    (out_dir / "quest_ranking_report.txt").write_text(report, encoding="utf-8")
    (out_dir / "quest_ranking_result.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[保存完了] {out_dir / 'quest_ranking_report.txt'}")


if __name__ == "__main__":
    run_quest_simulations(100_000)
