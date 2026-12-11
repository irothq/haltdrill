# SPDX-License-Identifier: Apache-2.0
"""Erzeugt die PNG-Symbole der Handy-App (nur Standardbibliothek): roter Knopf auf dunklem Grund.

Aufruf: python3 tools/app_icons.py   (schreibt src/haltdrill/app/icon-{180,192,512}.png)
Vorläufig: das Zeichen stammt nicht von Design und trägt keine irot-Marke.
"""

import struct
import zlib
from pathlib import Path

ZIEL = Path(__file__).resolve().parent.parent / "src" / "haltdrill" / "app"
GRUND = (20, 24, 31)
ROT = (217, 45, 32)
WEISS = (255, 255, 255)
RAUMBREITE = 4  # 4 × 4 Teilpunkte je Pixel gegen Treppen am Rand


def _farbe(x: float, y: float) -> tuple[int, int, int]:
    """Farbe an einer Stelle im Einheitsquadrat."""
    dx, dy = x - 0.5, y - 0.5
    if dx * dx + dy * dy <= 0.36 ** 2:
        if abs(dx) <= 0.13 and abs(dy) <= 0.13:  # weißes Stopp-Quadrat
            return WEISS
        return ROT
    return GRUND


def png(groesse: int) -> bytes:
    zeilen = bytearray()
    for py in range(groesse):
        zeilen.append(0)  # Filter «none»
        for px in range(groesse):
            summe = [0, 0, 0]
            for sy in range(RAUMBREITE):
                for sx in range(RAUMBREITE):
                    f = _farbe((px + (sx + 0.5) / RAUMBREITE) / groesse,
                               (py + (sy + 0.5) / RAUMBREITE) / groesse)
                    for i in range(3):
                        summe[i] += f[i]
            zeilen.extend(s // RAUMBREITE**2 for s in summe)

    def block(art: bytes, daten: bytes) -> bytes:
        rumpf = art + daten
        return struct.pack(">I", len(daten)) + rumpf + struct.pack(">I", zlib.crc32(rumpf))

    kopf = struct.pack(">IIBBBBB", groesse, groesse, 8, 2, 0, 0, 0)  # 8 Bit, RGB
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", kopf)
            + block(b"IDAT", zlib.compress(bytes(zeilen), 9)) + block(b"IEND", b""))


if __name__ == "__main__":
    for groesse in (180, 192, 512):
        pfad = ZIEL / f"icon-{groesse}.png"
        pfad.write_bytes(png(groesse))
        print(pfad, pfad.stat().st_size, "Bytes")
