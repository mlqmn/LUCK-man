from dataclasses import replace
from unittest import TestCase

from riichi import Hand, Rules, WinContext, analyze
from riichi.hand import parse_meld
from riichi.tiles import Wind, cycle_dora, parse_tile, parse_tiles

PINFU = "123m34555p456678s"
SANMA_PINFU = "12334555p456678s"
NO_YAKU = "123m45556p345789s"
DRAGON_MELDS = ("pon:555z", "pon:666z", "pon:777z")


def payments(score):
    return {payment.payer: payment.points for payment in score.payments}


def bonuses(score):
    return {bonus.romaji: bonus.han for bonus in score.bonuses}


class TileAndHandTests(TestCase):
    def test_parse_suits_and_physical_red_tile(self):
        self.assertEqual([tile.code for tile in parse_tiles("123M 0p 7S 1234567z")], [
            "1m", "2m", "3m", "0p", "7s", "1z", "2z", "3z", "4z", "5z", "6z", "7z",
        ])
        self.assertNotEqual(parse_tile("0p"), parse_tile("5p"))
        self.assertEqual(parse_tile("0p").index, parse_tile("5p").index)

    def test_reject_invalid_notation_and_melds(self):
        for text in ("123", "8z", "0z", "１２m", "1x", "1m,2m"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_tiles(text)
        for text in ("chi:891m", "chi:12m3p", "chi:123z", "pon:123m", "kan:555z", "pon555z"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_meld(text)

    def test_meld_or_indicator_cannot_add_a_fifth_tile(self):
        with self.assertRaisesRegex(ValueError, "more than four.*5m"):
            Hand.from_text("5m123p456s55z12p", melds=("ankan:5555m",))
        with self.assertRaisesRegex(ValueError, "more than four.*5p"):
            Hand.from_text(PINFU, dora="55p")

    def test_two_red_fives_and_a_missing_winning_label_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "one red"):
            Hand.from_text("123m34005p456678s")
        with self.assertRaisesRegex(ValueError, "winning tile"):
            Hand.from_text(PINFU, winning="0p")

    def test_dora_cycles_for_numbered_tiles_winds_and_dragons(self):
        for source, target in (("9m", "1m"), ("9p", "1p"), ("4z", "1z"), ("7z", "5z")):
            with self.subTest(source=source):
                self.assertEqual(cycle_dora(parse_tile(source).index), parse_tile(target).index)
                self.assertEqual(cycle_dora(parse_tile(target).index, reverse=True), parse_tile(source).index)


class ReadinessTests(TestCase):
    def test_tenpai_waits_and_visible_copies(self):
        hand = Hand.from_text("123m34555p45667s", dora="555s")
        result = analyze(hand)
        self.assertEqual(result.status, "tenpai")
        self.assertEqual(result.readiness.shanten, 0)
        self.assertEqual([(wait.tile, wait.unseen_copies) for wait in result.readiness.waits], [
            ("5s", 0), ("8s", 4),
        ])

    def test_after_draw_shows_discards_that_restore_tenpai(self):
        result = analyze(Hand.from_text("123m34555p45667s7z"))
        self.assertEqual(result.status, "tenpai")
        best = {option.tile: option.waits for option in result.readiness.discards}
        self.assertIn("7z", best)
        self.assertEqual([wait.tile for wait in best["7z"]], ["5s", "8s"])

    def test_incomplete_shape_is_two_shanten(self):
        result = analyze(Hand.from_text("13569m123459p443s"))
        self.assertEqual(result.status, "noten")
        self.assertEqual(result.readiness.shanten, 2)
        self.assertTrue(result.readiness.discards)
        self.assertIsNone(result.score)

    def test_complete_shape_with_no_winning_tile_prompts_for_it(self):
        result = analyze(Hand.from_text(PINFU))
        self.assertEqual(result.readiness.shanten, -1)
        self.assertEqual(result.status, "choose_winning_tile")
        self.assertIsNone(result.score)

    def test_complete_shape_without_yaku_shows_readiness_before_the_claim(self):
        result = analyze(Hand.from_text(NO_YAKU, winning="5p", dora="4p"))
        self.assertEqual(result.status, "no_yaku")
        self.assertIsNone(result.score)
        self.assertEqual(result.readiness.shanten, -1)
        self.assertEqual(result.before_win.shanten, 0)
        self.assertIn("5p", [wait.tile for wait in result.before_win.waits])

    def test_seven_pairs_and_thirteen_orphans_waits(self):
        cases = (
            ("1122m3344p55s667z", ["7z"]),
            ("19m19p19s1234567z", "1m 9m 1p 9p 1s 9s 1z 2z 3z 4z 5z 6z 7z".split()),
        )
        for notation, expected in cases:
            with self.subTest(notation=notation):
                result = analyze(Hand.from_text(notation))
                self.assertEqual(result.readiness.shanten, 0)
                self.assertEqual([wait.tile for wait in result.readiness.waits], expected)

    def test_open_hand_cannot_wait_on_a_fifth_copy(self):
        hand = Hand.from_text("9m123s", melds=("pon:999m", "pon:111z", "pon:222z"))
        result = analyze(hand)
        self.assertEqual(result.status, "noten")
        self.assertEqual(result.readiness.shanten, 1)
        self.assertEqual(result.readiness.waits, ())


class ScoreTests(TestCase):
    def test_pinfu_ron_and_tsumo_point_tables(self):
        hand = Hand.from_text(PINFU, winning="8s")
        ron = analyze(hand, WinContext(discarder=Wind.W, honba=2, riichi_sticks=1)).score
        self.assertEqual((ron.han, ron.fu, ron.total_points), (1, 30, 2600))
        self.assertEqual(payments(ron), {"W": 1600})
        self.assertEqual(ron.yaku[0].japanese, "平和")
        self.assertEqual((ron.honba_points, ron.riichi_points), (600, 1000))

        tsumo = analyze(hand, WinContext(method="tsumo")).score
        self.assertEqual((tsumo.han, tsumo.fu, tsumo.total_points), (2, 20, 1500))
        self.assertEqual(payments(tsumo), {"E": 700, "W": 400, "N": 400})
        dealer = analyze(hand, WinContext(method="tsumo", seat_wind=Wind.E)).score
        self.assertEqual(payments(dealer), {"S": 700, "W": 700, "N": 700})

    def test_seven_pairs_have_twenty_five_fu(self):
        result = analyze(Hand.from_text("1122m3344p55s6677z", winning="7z")).score
        self.assertEqual((result.han, result.fu, result.total_points), (2, 25, 1600))
        self.assertEqual(result.yaku[0].romaji, "Chiitoitsu")

    def test_thirteen_orphans_double_yakuman_switch(self):
        hand = Hand.from_text("19m19p19s11234567z", winning="1z")
        single = analyze(hand).score
        double = analyze(hand, rules=Rules(double_yakuman=True)).score
        self.assertEqual((single.yakuman, single.total_points), (1, 32000))
        self.assertEqual((double.yakuman, double.total_points), (2, 64000))

    def test_open_tanyao_is_optional_and_dora_cannot_replace_yaku(self):
        hand = Hand.from_text("34555p456678s", winning="8s", melds=("chi:234m",), dora="4p")
        self.assertEqual(analyze(hand).score.han, 4)
        self.assertEqual(analyze(hand, rules=Rules(open_tanyao=False)).status, "no_yaku")

    def test_aka_dora_and_ura_dora_rules(self):
        hand = Hand.from_text("123m34055p456678s", winning="8s", dora="4p", ura_dora="5s")
        riichi = WinContext(riichi=1)
        score = analyze(hand, riichi).score
        self.assertEqual((score.han, score.limit, score.total_points), (8, "baiman", 16000))
        self.assertEqual(bonuses(score), {"Dora": 3, "Ura dora": 2, "Aka dora": 1})
        self.assertNotIn("Ura dora", bonuses(analyze(hand).score))
        self.assertNotIn("Ura dora", bonuses(analyze(hand, riichi, Rules(ura_dora=False)).score))
        self.assertNotIn("Aka dora", bonuses(analyze(hand, riichi, Rules(red_dora=False)).score))

    def test_four_ordinary_fives_do_not_create_a_phantom_aka_dora(self):
        hand = Hand.from_text("22m345p067s", winning="7s", melds=("ankan:5555m", "kan:2222z"))
        self.assertEqual(bonuses(analyze(hand).score), {"Aka dora": 1})

    def test_dora_tile_types_match_indicator_input(self):
        actual = Hand.from_text(PINFU, winning="8s", dora="5p", ura_dora="6s", dora_input="tiles")
        indicators = Hand.from_text(PINFU, winning="8s", dora="4p", ura_dora="5s")
        context = WinContext(riichi=1)
        self.assertEqual(analyze(actual, context), analyze(indicators, context))

    def test_kiriage_and_kazoe_limits(self):
        hand = Hand.from_text(PINFU, winning="8s", dora="4p")
        self.assertEqual(analyze(hand).score.total_points, 7700)
        self.assertEqual(analyze(hand, rules=Rules(kiriage=True)).score.total_points, 8000)
        edge_wait = replace(hand, winning=parse_tile("3m"))
        mangan = analyze(edge_wait, WinContext(riichi=1), Rules(kiriage=True)).score
        self.assertEqual((mangan.han, mangan.fu, mangan.limit, mangan.total_points), (4, 40, "mangan", 8000))
        many_dora = Hand.from_text(PINFU, winning="8s", dora="5p5p5p5p5p", dora_input="tiles")
        self.assertEqual(analyze(many_dora).score.total_points, 32000)
        self.assertEqual(analyze(many_dora, rules=Rules(kazoe_yakuman=False)).score.total_points, 24000)

    def test_ankan_keeps_hand_closed_and_supports_rinshan(self):
        hand = Hand.from_text("123345p456s55z", winning="5z", melds=("ankan:9999m",))
        score = analyze(hand, WinContext(method="tsumo", event="rinshan")).score
        self.assertTrue(hand.closed)
        self.assertEqual((score.han, score.fu, score.total_points), (2, 60, 4000))
        self.assertIn("Rinshan kaihou", [yaku.romaji for yaku in score.yaku])

    def test_validate_timing_and_winner_context(self):
        pinfu = Hand.from_text(PINFU, winning="8s")
        with self.assertRaisesRegex(ValueError, "incompatible"):
            WinContext(method="ron", event="haitei")
        with self.assertRaisesRegex(ValueError, "declared kan"):
            analyze(pinfu, WinContext(method="tsumo", event="rinshan"))
        with self.assertRaisesRegex(ValueError, "opponent's seat"):
            analyze(pinfu, WinContext(discarder=Wind.S))
        opened = Hand.from_text("34555p456678s", winning="8s", melds=("chi:123m",))
        with self.assertRaisesRegex(ValueError, "closed hand"):
            analyze(opened, WinContext(riichi=1))


class SanmaTests(TestCase):
    def test_two_payers_for_sanma_tsumo_and_two_hundred_ron_honba(self):
        hand = Hand.from_text(SANMA_PINFU, winning="8s")
        rules = Rules(players=3)
        tsumo = analyze(hand, WinContext(method="tsumo", honba=1), rules).score
        self.assertEqual(payments(tsumo), {"E": 800, "W": 500})
        self.assertEqual(tsumo.total_points, 1300)
        ron = analyze(hand, WinContext(honba=1), rules).score
        self.assertEqual(ron.total_points, 1200)
        dealer = analyze(hand, WinContext(method="tsumo", seat_wind=Wind.E), rules).score
        self.assertEqual(payments(dealer), {"S": 700, "W": 700})

    def test_north_extraction_and_west_indicator_bonus(self):
        hand = Hand.from_text(SANMA_PINFU, winning="8s", nuki=2, dora="3z")
        score = analyze(hand, WinContext(method="tsumo"), Rules(players=3)).score
        self.assertEqual(bonuses(score), {"Dora": 2, "Nuki dora": 2})
        self.assertEqual((score.han, score.total_points), (6, 9000))

    def test_sanma_character_dora_wraps_between_one_and_nine(self):
        context = WinContext(method="tsumo")
        sanma = Rules(players=3)
        indicators = Hand.from_text("999m12345655p789s", winning="9s", dora="1m")
        actual = Hand.from_text("999m12345655p789s", winning="9s", dora="9m", dora_input="tiles")
        self.assertEqual(analyze(indicators, context, sanma), analyze(actual, context, sanma))
        self.assertEqual(bonuses(analyze(indicators, context, sanma).score), {"Dora": 3})

    def test_invalid_sanma_tiles_calls_and_seats(self):
        sanma = Rules(players=3)
        with self.assertRaisesRegex(ValueError, "only 1m and 9m"):
            analyze(Hand.from_text(PINFU), rules=sanma)
        with self.assertRaisesRegex(ValueError, "chi calls"):
            analyze(Hand.from_text("34555p456678s", melds=("chi:123p",)), rules=sanma)
        with self.assertRaisesRegex(ValueError, "East, South, and West"):
            analyze(Hand.from_text(SANMA_PINFU), WinContext(seat_wind=Wind.N), sanma)
        with self.assertRaisesRegex(ValueError, "available in Sanma"):
            analyze(Hand.from_text(PINFU, nuki=1))


class OptionalRuleTests(TestCase):
    def test_pao_splits_ron_and_assigns_honba_to_the_liable_seat(self):
        hand = Hand.from_text("123m55p", winning="3m", melds=DRAGON_MELDS)
        context = WinContext(discarder=Wind.E, pao_seat=Wind.W, honba=1, riichi_sticks=1)
        score = analyze(hand, context).score
        self.assertEqual(payments(score), {"E": 16000, "W": 16300})
        self.assertEqual((score.pao_yaku, score.total_points), ("Daisangen", 33300))
        self.assertEqual(payments(analyze(hand, replace(context, discarder=Wind.W)).score), {"W": 32300})
        self.assertEqual(payments(analyze(hand, context, Rules(pao=False)).score), {"E": 32300})

    def test_pao_tsumo_only_reassigns_the_confirmed_yakuman(self):
        hand = Hand.from_text("11z222z", winning="2z", melds=DRAGON_MELDS)
        context = WinContext(method="tsumo", pao_seat=Wind.W, honba=1)
        score = analyze(hand, context).score
        self.assertEqual(score.yakuman, 2)
        self.assertEqual(payments(score), {"E": 16000, "W": 40300, "N": 8000})
        self.assertEqual(score.total_points, 64300)

    def test_pao_needs_a_confirmed_yakuman_and_ron_discarder(self):
        context = WinContext(pao_seat=Wind.W)
        with self.assertRaisesRegex(ValueError, "confirmed Daisangen or Daisuushii"):
            analyze(Hand.from_text(PINFU, winning="8s"), context)
        with self.assertRaisesRegex(ValueError, "discarder"):
            analyze(Hand.from_text("123m55p", winning="3m", melds=DRAGON_MELDS), context)

    def test_daisuushii_pao_uses_the_enabled_double_multiplier(self):
        wind_melds = ("pon:111z", "pon:222z", "pon:333z", "pon:444z")
        hand = Hand.from_text("55p", winning="5p", melds=wind_melds)
        context = WinContext(method="tsumo", pao_seat=Wind.E)
        single = analyze(hand, context).score
        double = analyze(hand, context, Rules(double_yakuman=True)).score
        self.assertEqual(payments(single), {"E": 32000})
        self.assertEqual(payments(double), {"E": 64000})

    def test_renhou_rule_and_local_yakuman_switches(self):
        hand = Hand.from_text(NO_YAKU, winning="5p")
        context = WinContext(event="renhou")
        with self.assertRaisesRegex(ValueError, "Enable a Renhou rule"):
            analyze(hand, context)
        self.assertEqual(analyze(hand, context, Rules(renhou="five_han")).score.total_points, 8000)
        self.assertEqual(analyze(hand, context, Rules(renhou="yakuman")).score.total_points, 32000)

        circles = Hand.from_text("22334455667788p", winning="4p")
        self.assertEqual(analyze(circles).score.yakuman, 0)
        self.assertEqual(analyze(circles, rules=Rules(daisharin=True)).score.yaku[0].japanese, "大車輪")
        bamboo = Hand.from_text("22334455667788s", winning="4s")
        self.assertEqual(analyze(bamboo, rules=Rules(daisharin_other_suits=True)).score.yaku[0].japanese, "大竹林")
        honors = Hand.from_text("11223344556677z", winning="7z")
        self.assertEqual(analyze(honors).score.yakuman, 1)
        self.assertEqual(analyze(honors, rules=Rules(daichisei=True)).score.yakuman, 2)
