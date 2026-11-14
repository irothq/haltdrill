# SPDX-License-Identifier: Apache-2.0
"""Die Person am Drill: bekommt Anweisungen und bestätigt Handgriffe."""

from __future__ import annotations

from typing import Protocol


class Bediener(Protocol):
    def melden(self, text: str) -> None: ...

    def bestaetigen(self, text: str) -> None:
        """Blockiert, bis die Person den Handgriff ausgeführt und bestätigt hat."""
        ...


class KeinBediener(RuntimeError):
    """Ein Handgriff ist nötig, aber niemand kann ihn bestätigen (z. B. Drill im Zeitplan)."""

    def __init__(self, text: str):
        super().__init__(f"Handgriff verlangt, aber niemand bestätigt ihn: {text}")


class Konsole:
    def melden(self, text: str) -> None:
        print(text, flush=True)

    def bestaetigen(self, text: str) -> None:
        try:
            input(f"{text}\n  → Enter, sobald erledigt: ")
        except EOFError:  # keine Eingabe (Zeitplan, Umleitung): nicht als Bestätigung werten
            raise KeinBediener(f"{text} (Eingabe geschlossen)") from None


class Still:
    """Für vollautomatische Drills: meldet nichts und darf nichts bestätigen müssen."""

    def melden(self, text: str) -> None:
        pass

    def bestaetigen(self, text: str) -> None:
        raise KeinBediener(text)
