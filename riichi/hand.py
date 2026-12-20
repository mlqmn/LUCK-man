"""Validated hand input and rule settings shared by the CLI and desktop app."""

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from .tiles import SANMA_EXCLUDED, TILE_CODES, Tile, Wind, parse_tile, parse_tiles

MeldKind = Literal["chi", "pon", "kan", "ankan"]
WinMethod = Literal["ron", "tsumo"]
WinEvent = Literal["normal", "haitei", "houtei", "rinshan", "chankan", "tenhou", "chiihou", "renhou"]
DoraInput = Literal["indicators", "tiles"]
RenhouRule = Literal["off", "five_han", "yakuman"]

EVENT_METHOD = {
    "haitei": "tsumo",
    "houtei": "ron",
    "rinshan": "tsumo",
    "chankan": "ron",
    "tenhou": "tsumo",
    "chiihou": "tsumo",
    "renhou": "ron",
}
FIRST_TURN_EVENTS = ("tenhou", "chiihou", "renhou")


@dataclass(frozen=True)
class Meld:
    kind: MeldKind
    tiles: tuple[Tile, ...]

    def __post_init__(self) -> None:
        if self.kind not in ("chi", "pon", "kan", "ankan"):
            raise ValueError("Use chi, pon, kan, or ankan for the meld type.")
        expected = 4 if self.kind in ("kan", "ankan") else 3
        if len(self.tiles) != expected:
            raise ValueError(f"A {self.kind} requires {expected} tiles.")
        indices = sorted(tile.index for tile in self.tiles)
        start = indices[0]
        if self.kind == "chi":
            if start >= 27 or start % 9 > 6 or indices != list(range(start, start + 3)):
                raise ValueError("A chi requires three consecutive tiles in one numbered suit.")
        elif len(set(indices)) != 1:
            raise ValueError(f"All tiles in a {self.kind} must have the same suit and rank.")

    @property
    def open(self) -> bool:
        return self.kind != "ankan"


def parse_meld(notation: str) -> Meld:
    kind, separator, labels = notation.lower().partition(":")
    if not separator:
        raise ValueError("Use kind:tiles for melds, for example chi:123m.")
    return Meld(kind.strip(), parse_tiles(labels))


@dataclass(frozen=True)
class Rules:
    players: Literal[3, 4] = 4
    open_tanyao: bool = True
    red_dora: bool = True
    ura_dora: bool = True
    kiriage: bool = False
    kazoe_yakuman: bool = True
    double_yakuman: bool = False
    pao: bool = True
    renhou: RenhouRule = "off"
    daisharin: bool = False
    daisharin_other_suits: bool = False
    daichisei: bool = False

    def __post_init__(self) -> None:
        if self.players not in (3, 4):
            raise ValueError("Select Sanma (3 players) or Yonma (4 players).")
        if self.renhou not in ("off", "five_han", "yakuman"):
            raise ValueError("Set the Renhou rule to off, five_han, or yakuman.")

    @property
    def sanma(self) -> bool:
        return self.players == 3

    @property
    def seats(self) -> tuple[Wind, ...]:
        return (Wind.E, Wind.S, Wind.W) if self.sanma else tuple(Wind)


@dataclass(frozen=True)
class Hand:
    concealed: tuple[Tile, ...]
    winning: Tile | None = None
    melds: tuple[Meld, ...] = ()
    dora: tuple[Tile, ...] = ()
    ura_dora: tuple[Tile, ...] = ()
    dora_input: DoraInput = "indicators"
    nuki: int = 0

    def __post_init__(self) -> None:
        if len(self.melds) > 4:
            raise ValueError("A hand can have up to four declared melds.")
        before_draw = 13 - 3 * len(self.melds)
        if len(self.concealed) not in (before_draw, before_draw + 1):
            raise ValueError(f"Enter {before_draw} or {before_draw + 1} tiles outside the declared melds.")
        if self.winning is not None and (not self.after_draw or self.winning not in self.concealed):
            raise ValueError("The winning tile must be among the tiles entered for a full hand.")
        if len(self.dora) > 5 or len(self.ura_dora) > 5:
            raise ValueError("Enter at most five dora and five ura-dora entries.")
        if self.dora_input not in ("indicators", "tiles"):
            raise ValueError("Use indicators or tile types for the dora input.")
        if not 0 <= self.nuki <= 4:
            raise ValueError("Enter between zero and four extracted North tiles.")

        for index, count in Counter(tile.index for tile in self.visible_tiles).items():
            if count > 4:
                raise ValueError(f"There are more than four visible tiles of type {TILE_CODES[index]}.")
        for tile, count in Counter(tile for tile in self.visible_tiles if tile.red).items():
            if count > 1:
                raise ValueError(f"Enter at most one red {tile.code}.")

    @classmethod
    def from_text(
        cls, tiles: str, *, winning: str = "", melds: tuple[str, ...] = (),
        dora: str = "", ura_dora: str = "", dora_input: DoraInput = "indicators", nuki: int = 0,
    ) -> "Hand":
        return cls(
            concealed=parse_tiles(tiles),
            winning=parse_tile(winning) if winning.strip() else None,
            melds=tuple(parse_meld(meld) for meld in melds),
            dora=parse_tiles(dora),
            ura_dora=parse_tiles(ura_dora),
            dora_input=dora_input,
            nuki=nuki,
        )

    @property
    def tiles(self) -> tuple[Tile, ...]:
        return self.concealed + tuple(tile for meld in self.melds for tile in meld.tiles)

    @property
    def visible_tiles(self) -> tuple[Tile, ...]:
        tiles = self.tiles + (Tile(Wind.N),) * self.nuki
        return tiles + self.dora + self.ura_dora if self.dora_input == "indicators" else tiles

    @property
    def closed(self) -> bool:
        return all(not meld.open for meld in self.melds)

    @property
    def after_draw(self) -> bool:
        return len(self.concealed) + 3 * len(self.melds) == 14

    def validate_rules(self, rules: Rules) -> None:
        if rules.sanma:
            if any(tile.index in SANMA_EXCLUDED for tile in (*self.tiles, *self.dora, *self.ura_dora)):
                raise ValueError("Sanma uses only 1m and 9m from the character suit.")
            if any(meld.kind == "chi" for meld in self.melds):
                raise ValueError("Sanma does not allow chi calls.")
        elif self.nuki:
            raise ValueError("Extracted North tiles (nuki-dora) are available in Sanma.")


@dataclass(frozen=True)
class WinContext:
    method: WinMethod = "ron"
    seat_wind: Wind = Wind.S
    round_wind: Wind = Wind.E
    riichi: int = 0
    ippatsu: bool = False
    event: WinEvent = "normal"
    honba: int = 0
    riichi_sticks: int = 0
    discarder: Wind | None = None
    pao_seat: Wind | None = None

    def __post_init__(self) -> None:
        if self.method not in ("ron", "tsumo"):
            raise ValueError("Select ron (discard win) or tsumo (self-draw).")
        if not isinstance(self.seat_wind, Wind) or not isinstance(self.round_wind, Wind):
            raise ValueError("Use E, S, W, or N for winds.")
        if self.riichi not in (0, 1, 2):
            raise ValueError("Use 0, 1, or 2 for the riichi declaration.")
        if self.honba < 0 or self.riichi_sticks < 0:
            raise ValueError("Honba and riichi stick counts must be nonnegative.")
        if self.event != "normal" and EVENT_METHOD.get(self.event) != self.method:
            raise ValueError(f"The event {self.event} is incompatible with {self.method}.")
        if self.ippatsu and (not self.riichi or self.event in ("rinshan", "houtei")):
            raise ValueError("Ippatsu requires an uninterrupted riichi opportunity.")
        if self.event in FIRST_TURN_EVENTS:
            if self.riichi or (self.event == "tenhou") != (self.seat_wind == Wind.E):
                raise ValueError("Tenhou requires a dealer; Chiihou and Renhou require a non-dealer. Use no riichi.")

    def validate_hand(self, hand: Hand, rules: Rules) -> None:
        if self.seat_wind not in rules.seats:
            raise ValueError("Sanma has East, South, and West seats.")
        opponents = set(rules.seats) - {self.seat_wind}
        if self.method == "ron" and self.discarder is not None and self.discarder not in opponents:
            raise ValueError("Select an opponent's seat as the discarder.")
        if rules.pao and self.pao_seat is not None and self.pao_seat not in opponents:
            raise ValueError("Select an opponent's seat for pao liability.")
        if self.riichi and not hand.closed:
            raise ValueError("Riichi requires a closed hand (menzen).")
        if self.event in FIRST_TURN_EVENTS and (hand.melds or hand.nuki):
            raise ValueError("A first-turn win requires a hand without declared melds or extracted North tiles.")
        if self.event == "renhou" and rules.renhou == "off":
            raise ValueError("Enable a Renhou rule to select the Renhou event.")
        if self.event == "rinshan" and not any(len(meld.tiles) == 4 for meld in hand.melds):
            raise ValueError("Rinshan requires a declared kan.")
