"""Translate validated app inputs to MahjongRepository and resolve payments."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from mahjong.agari import Agari
from mahjong.hand_calculating.hand import HandCalculator
from mahjong.hand_calculating.hand_config import HandConfig, OptionalRules
from mahjong.hand_calculating.scores import ScoresCalculator, ScoresResult
from mahjong.meld import Meld as EngineMeld
from mahjong.shanten import Shanten

from .hand import Hand, Rules, WinContext
from .terms import YAKU_TERMS
from .tiles import DRAGONS, SANMA_EXCLUDED, TILE_CODES, TILE_COUNT, WINDS, Tile, Wind, cycle_dora


@dataclass(frozen=True)
class WaitTile:
    tile: str
    unseen_copies: int


@dataclass(frozen=True)
class DiscardOption:
    tile: str
    waits: tuple[WaitTile, ...]


@dataclass(frozen=True)
class Readiness:
    shanten: int
    waits: tuple[WaitTile, ...] = ()
    discards: tuple[DiscardOption, ...] = ()


@dataclass(frozen=True)
class YakuValue:
    romaji: str
    japanese: str
    english: str
    han: int = 0
    yakuman: int = 0


@dataclass(frozen=True)
class Payment:
    payer: str
    points: int


@dataclass(frozen=True)
class Score:
    han: int | None
    fu: int | None
    yakuman: int
    limit: str | None
    yaku: tuple[YakuValue, ...]
    bonuses: tuple[YakuValue, ...]
    fu_details: tuple[dict, ...]
    payments: tuple[Payment, ...]
    honba_points: int
    riichi_points: int
    total_points: int
    pao_yaku: str | None


@dataclass(frozen=True)
class Analysis:
    status: str
    readiness: Readiness
    score: Score | None = None
    before_win: Readiness | None = None


def analyze(hand: Hand, context: WinContext = WinContext(), rules: Rules = Rules()) -> Analysis:
    """Analyze a hand before or after a draw, and score a specified winning tile."""
    hand.validate_rules(rules)
    context.validate_hand(hand, rules)
    visible = Counter(tile.index for tile in hand.visible_tiles)
    declared = Counter(tile.index for meld in hand.melds for tile in meld.tiles)

    if hand.after_draw and Agari.is_agari(_counts(hand.concealed)):
        complete = Readiness(-1)
        if hand.winning is None:
            return Analysis("choose_winning_tile", complete)
        score = _score(hand, hand.winning, context, rules)
        if score is not None:
            return Analysis("agari", complete, score)
        before_win = _pre_draw(_remove_one(hand.concealed, hand.winning), declared, visible, rules)
        return Analysis("no_yaku", complete, before_win=before_win)

    if hand.after_draw:
        choices = [
            (tile, _pre_draw(_remove_one(hand.concealed, tile), declared, visible, rules))
            for tile in dict.fromkeys(hand.concealed)
        ]
        best = min(readiness.shanten for _, readiness in choices)
        discards = tuple(DiscardOption(tile.code, state.waits) for tile, state in choices if state.shanten == best)
        readiness = Readiness(best, discards=discards)
    else:
        readiness = _pre_draw(hand.concealed, declared, visible, rules)
    return Analysis("tenpai" if readiness.shanten == 0 else "noten", readiness)


def _counts(tiles: tuple[Tile, ...]) -> list[int]:
    counts = [0] * TILE_COUNT
    for tile in tiles:
        counts[tile.index] += 1
    return counts


def _remove_one(tiles: tuple[Tile, ...], tile: Tile) -> tuple[Tile, ...]:
    index = tiles.index(tile)
    return tiles[:index] + tiles[index + 1:]


def _pre_draw(
    tiles: tuple[Tile, ...], declared: Counter, visible: Counter, rules: Rules,
) -> Readiness:
    counts = _counts(tiles)
    closed_shape = not declared
    shanten = Shanten.calculate_shanten(counts, closed_shape, closed_shape, rules.sanma)
    if shanten != 0:
        return Readiness(shanten)

    waits = []
    for index, count in enumerate(counts):
        if count + declared[index] == 4 or (rules.sanma and index in SANMA_EXCLUDED):
            continue
        counts[index] += 1
        if Agari.is_agari(counts):
            waits.append(WaitTile(TILE_CODES[index], 4 - visible[index]))
        counts[index] -= 1
    # A structural wait requiring a fifth tile in the player's own hand is not tenpai.
    return Readiness(0 if waits else 1, tuple(waits))


def _score(hand: Hand, winning: Tile, context: WinContext, rules: Rules) -> Score | None:
    tile_ids, melds = _engine_tiles(hand)
    win_id = tile_ids[hand.concealed.index(winning)]
    # The engine reserves one ID per suit for the red five. Count the physical red
    # labels directly so sets with four ordinary fives in a suit also score correctly.
    aka_han = sum(tile.red for tile in hand.tiles) if rules.red_dora else 0
    event_flags = {} if context.event == "normal" else {f"is_{context.event}": True}
    config = HandConfig(
        is_tsumo=context.method == "tsumo",
        is_riichi=context.riichi == 1,
        is_daburu_riichi=context.riichi == 2,
        is_ippatsu=context.ippatsu,
        player_wind=context.seat_wind,
        round_wind=context.round_wind,
        tsumi_number=context.honba,
        kyoutaku_number=context.riichi_sticks,
        num_nuki_dora=hand.nuki,
        options=OptionalRules(
            is_three_player=rules.sanma,
            has_open_tanyao=rules.open_tanyao,
            has_double_yakuman=rules.double_yakuman,
            kazoe_limit=HandConfig.KAZOE_LIMITED if rules.kazoe_yakuman else HandConfig.KAZOE_SANBAIMAN,
            kiriage=rules.kiriage,
            renhou_as_yakuman=rules.renhou == "yakuman",
            has_daisharin=rules.daisharin,
            has_daisharin_other_suits=rules.daisharin_other_suits,
            has_daichisei=rules.daichisei,
        ),
        **event_flags,
    )

    class RedDoraScores(ScoresCalculator):
        @staticmethod
        def calculate_scores(han, fu, config, is_yakuman=False):
            return ScoresCalculator.calculate_scores(han + (0 if is_yakuman else aka_han), fu, config, is_yakuman)

    def indicator_ids(tiles: tuple[Tile, ...]) -> list[int]:
        if hand.dora_input == "tiles":
            return [4 * cycle_dora(tile.index, sanma=rules.sanma, reverse=True) for tile in tiles]
        return [4 * tile.index for tile in tiles]

    result = HandCalculator.estimate_hand_value(
        tile_ids, win_id, melds=melds, config=config,
        dora_indicators=indicator_ids(hand.dora),
        ura_dora_indicators=indicator_ids(hand.ura_dora) if rules.ura_dora else (),
        scores_calculator_factory=RedDoraScores if aka_han else ScoresCalculator,
    )
    if result.error == HandCalculator.ERR_NO_YAKU:
        return None
    if result.error:
        raise ValueError(f"Cannot score this claim: {result.error.replace('_', ' ')}.")

    yakuman = sum(item.han_closed // 13 for item in result.yaku if item.is_yakuman)
    yaku = []
    bonuses = []
    for item in result.yaku:
        value = item.han_open if result.is_open_hand and item.han_open else item.han_closed
        if item.name == "Dora":
            if value > hand.nuki:
                bonuses.append(_named_yaku("Dora", han=value - hand.nuki))
            if hand.nuki:
                bonuses.append(_named_yaku("Nuki Dora", han=hand.nuki))
        elif item.name == "Ura Dora":
            bonuses.append(_named_yaku(item.name, han=value))
        elif item.is_yakuman:
            yaku.append(_named_yaku(item.name, yakuman=value // 13))
        else:
            yaku.append(_named_yaku(item.name, han=value))
    if aka_han and not yakuman:
        bonuses.append(_named_yaku("Aka Dora", han=aka_han))

    liability = _pao_yaku(hand, result.yaku, context, rules)
    payments = _payments(result.cost, context, rules, yakuman, liability)
    honba_points = 100 * (rules.players - 1) * context.honba
    riichi_points = result.cost["kyoutaku_bonus"]
    han = None if yakuman else result.han + aka_han
    limit = result.cost["yaku_level"] or None
    if limit is None and han is not None and result.fu * 2 ** (han + 2) >= 2000:
        limit = "mangan"
    return Score(
        han=han,
        fu=None if yakuman else result.fu,
        yakuman=yakuman,
        limit=limit,
        yaku=tuple(yaku), bonuses=tuple(bonuses),
        fu_details=tuple(result.fu_details or ()) if not yakuman else (),
        payments=payments, honba_points=honba_points, riichi_points=riichi_points,
        total_points=sum(payment.points for payment in payments) + riichi_points,
        pao_yaku=liability[0] if liability else None,
    )


def _engine_tiles(hand: Hand) -> tuple[list[int], list[EngineMeld]]:
    used = Counter()
    tile_ids = []
    for tile in hand.tiles:
        offset = used[tile.index]
        used[tile.index] += 1
        tile_ids.append(4 * tile.index + offset)

    melds = []
    start = len(hand.concealed)
    for meld in hand.melds:
        end = start + len(meld.tiles)
        kind = EngineMeld.KAN if meld.kind == "ankan" else meld.kind
        melds.append(EngineMeld(meld_type=kind, tiles=tile_ids[start:end], opened=meld.open))
        start = end
    return tile_ids, melds


def _named_yaku(name: str, *, han: int = 0, yakuman: int = 0) -> YakuValue:
    romaji, japanese, english = YAKU_TERMS.get(name, (name, "", name))
    return YakuValue(romaji, japanese, english, han, yakuman)


def _pao_yaku(hand: Hand, yaku, context: WinContext, rules: Rules) -> tuple[str, int] | None:
    if not rules.pao or context.pao_seat is None:
        return None
    for name, indices in (("Daisangen", DRAGONS), ("Dai Suushii", WINDS)):
        groups = [meld for meld in hand.melds if meld.tiles[0].index in indices]
        if len(groups) != len(indices) or not any(meld.open for meld in groups):
            continue
        for item in yaku:
            if item.name == name:
                if context.method == "ron" and context.discarder is None:
                    raise ValueError("Select the discarder for ron with a liable pao seat.")
                return YAKU_TERMS[name][0], item.han_closed // 13
    raise ValueError("Pao requires a confirmed Daisangen or Daisuushii from declared sets.")


def _payments(
    cost: ScoresResult, context: WinContext, rules: Rules,
    yakuman: int, liability: tuple[str, int] | None,
) -> tuple[Payment, ...]:
    amounts: dict[str, int] = defaultdict(int)
    opponents = tuple(seat for seat in rules.seats if seat != context.seat_wind)
    dealer = context.seat_wind == Wind.E
    if liability is None:
        if context.method == "ron":
            payer = context.discarder.name if context.discarder is not None else "discarder"
            amounts[payer] = cost["main"] + cost["main_bonus"]
        else:
            for seat in opponents:
                primary = dealer or seat == Wind.E
                amount = cost["main"] + cost["main_bonus"] if primary else cost["additional"] + cost["additional_bonus"]
                amounts[seat.name] = amount
    else:
        _, liable_units = liability
        liable_value = 8000 * liable_units * (6 if dealer else 4)
        honba = 100 * len(opponents) * context.honba
        if context.method == "ron":
            amounts[context.discarder.name] += cost["main"] - liable_value // 2
            amounts[context.pao_seat.name] += liable_value // 2 + honba
        else:
            other_base = 8000 * (yakuman - liable_units)
            for seat in opponents:
                amounts[seat.name] += other_base * (2 if dealer or seat == Wind.E else 1)
            amounts[context.pao_seat.name] += liable_value + honba

    return tuple(Payment(payer, points) for payer, points in amounts.items() if points)
