"""倍率ロジックの整合性テスト（標準ライブラリ unittest のみ）。
実行: python -m unittest discover -s tests
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import monst_common as mc  # noqa: E402
from monst_max_damage_optimizer import BERRIES_EL, Character, optimize_berries  # noqa: E402
from monst_ultimate_verification import PercentMeleeUnit, calc_percent_melee  # noqa: E402


class TestElement(unittest.TestCase):
    def test_light_dark_mutual_advantage(self):
        self.assertEqual(mc.elem_factor("光", "闇", "ultra"), 2.99)
        self.assertEqual(mc.elem_factor("闇", "光", "ultra"), 2.99)

    def test_same_element_is_neutral(self):
        # ラヴェンツァ(闇)に闇リンネは等倍
        self.assertEqual(mc.elem_factor("闇", "闇", "ultra"), 1.0)
        self.assertEqual(mc.elem_factor("木", "闇", "ultra"), 1.0)

    def test_cycle(self):
        for a, b in [("火", "木"), ("水", "火"), ("木", "水")]:
            self.assertGreater(mc.elem_factor(a, b, "ultra"), 1.0)
            self.assertLess(mc.elem_factor(b, a, "ultra"), 1.0)


class TestMines(unittest.TestCase):
    def test_mine_hits(self):
        for h in range(mc.MINES_HELD):
            self.assertEqual(mc.mine_hit_factor(h), 3.0)
        self.assertAlmostEqual(mc.mine_hit_factor(mc.MINES_HELD), 1.0 / mc.MINE_QUEST_MULT)

    def test_ten_hit_factor_counts_all_hits(self):
        # 地雷4hit(2クリ) + 地雷切れ6hit
        expected = 2 * 3.0 * 7.5 + 2 * 3.0 + 6 / mc.MINE_QUEST_MULT
        self.assertAlmostEqual(mc.yakumo_hits_factor(10, 2), expected)

    def test_calibration_reproduces_record(self):
        unit = ((mc.YAKUMO_BASE_ATK + mc.CAL_BASELINE_ADD) * 1.2 * (1.25 * 1.1 * 1.1)
                * 30.0 * mc.yakumo_hits_factor(10, 2) * 2.0 * 1.15)
        self.assertAlmostEqual(unit * mc.SAIKUTSU_Q / 1e12, mc.SAIKUTSU_RECORD / 1e12, places=6)


class TestPercentMelee(unittest.TestCase):
    kappa = PercentMeleeUnit("河童", "水", 0.20, has_ms=True)
    zeny = PercentMeleeUnit("ゼニー", "光", 0.20)

    def _calc(self, u, **kw):
        args = dict(boss_hp=1e9, elem_mult=1.0, direct_mult=1.0, weak_mult=3.0, weak_up_ss=2.0,
                    atk_buff=1.0, def_down=1.0, sleep_first_hit=1.0, rage_mult=1.0)
        args.update(kw)
        return calc_percent_melee(u, **args)

    def test_ms_not_applied_without_mines(self):
        self.assertEqual(self._calc(self.kappa)["damage"], self._calc(self.zeny)["damage"])

    def test_ms_applied_with_mines(self):
        with_mines = self._calc(self.kappa, mine_quest_mult=10.0)["damage"]
        self.assertEqual(with_mines, math.floor(self._calc(self.zeny)["damage"] * 1.5 * 10.0))

    def test_auto_body_hit_when_weak_is_worse(self):
        r = self._calc(self.zeny, weak_mult=1.0, weak_up_ss=2.0)  # 0.8 < 1.0
        self.assertTrue(r["better_hit_body"])
        self.assertEqual(r["weak_eff"], 1.0)


class TestBerries(unittest.TestCase):
    def test_berry_theoretical_max(self):
        self.assertEqual(sum(v for _, v in BERRIES_EL.values()), 15_400)

    def test_rinne_party_reaches_max(self):
        # README記載のリンネ編成で +15,400 を達成できる
        mk = lambda n, h, b, r: Character(n, "", "", h, b, r, 0, 1.2, 1.0)
        party = [mk("リンネ", "貫通", "パワー", "亜人"), mk("カグヤ", "貫通", "砲撃", "亜人"),
                 mk("大典太", "貫通", "バランス", "サムライ"), mk("パンドラ", "反射", "バランス", "亜人")]
        add, _ = optimize_berries(party)
        self.assertEqual(add, 15_400)


if __name__ == "__main__":
    unittest.main()
