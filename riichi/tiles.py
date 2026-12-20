"""Tile identities and compact Mahjong notation."""

import re
from dataclasses import dataclass
from enum import IntEnum

SUITS = "mps"
TILE_CODES = tuple(f"{rank}{suit}" for suit in SUITS for rank in range(1, 10)) + tuple(
    f"{rank}z" for rank in range(1, 8)
)
CLASS_NAMES = TILE_CODES + ("0m", "0p", "0s")
TILE_COUNT = len(TILE_CODES)
FIVES = frozenset((4, 13, 22))
SANMA_EXCLUDED = frozenset(range(1, 8))
WINDS = frozenset(range(27, 31))
DRAGONS = frozenset(range(31, 34))


class Wind(IntEnum):
    E = 27
    S = 28
    W = 29
    N = 30


@dataclass(frozen=True)
class Tile:
    index: int
    red: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.index < TILE_COUNT:
            raise ValueError("The tile index must be between 0 and 33.")
        if self.red and self.index not in FIVES:
            raise ValueError("Only rank-five tiles can be red.")

    @property
    def code(self) -> str:
        code = TILE_CODES[self.index]
        return f"0{code[1]}" if self.red else code


def parse_tiles(notation: str) -> tuple[Tile, ...]:
    """Parse strings such as '123m 405p 789s 11z'."""
    notation = notation.strip().lower()
    if not notation:
        return ()
    if re.fullmatch(r"(?:[0-9]+[mpsz]\s*)+", notation) is None:
        raise ValueError(f"Invalid tile notation: {notation!r}. Use m, p, s or z after the digits.")

    tiles = []
    for digits, suit in re.findall(r"([0-9]+)([mpsz])", notation):
        for digit in digits:
            rank = int(digit)
            if suit == "z":
                if not 1 <= rank <= 7:
                    raise ValueError(f"Invalid honor tile: {digit}z (use 1z through 7z).")
                tiles.append(Tile(26 + rank))
            else:
                index = 9 * SUITS.index(suit) + (rank or 5) - 1
                tiles.append(Tile(index, red=rank == 0))
    return tuple(tiles)


def parse_tile(notation: str) -> Tile:
    tiles = parse_tiles(notation)
    if len(tiles) != 1:
        raise ValueError(f"Enter exactly one tile, got {notation!r}.")
    return tiles[0]


def cycle_dora(index: int, *, sanma: bool = False, reverse: bool = False) -> int:
    step = -1 if reverse else 1
    if sanma and index in (0, 8):
        return 8 - index
    if index < 27:
        return (index // 9) * 9 + (index + step) % 9
    if index in WINDS:
        return 27 + (index - 27 + step) % 4
    return 31 + (index - 31 + step) % 3
