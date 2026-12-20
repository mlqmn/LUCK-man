"""Riichi Mahjong recognition, readiness analysis, and automatic scoring."""

from .hand import Hand, Meld, Rules, WinContext
from .scoring import Analysis, analyze

__all__ = ["Analysis", "Hand", "Meld", "Rules", "WinContext", "analyze"]
