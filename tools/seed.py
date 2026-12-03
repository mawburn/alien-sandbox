"""Seeds the Stone Pond world with the two starting genomes of the old world.

Usage: python seed.py plants <count>       Primitive_Plant.genome, colour 7
       python seed.py herbivores <count>   Primitive_Herbivore.genome, colour 4
Seeds are placed at random, most of them around the two food sources, never inside rocks.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import W, H
import drifter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KINDS = {"plants": ("Primitive_Plant.genome", 7), "herbivores": ("Primitive_Herbivore.genome", 4)}
SOURCES = [(1294, 2675, 95, 0.7), (4340, 983, 58, 0.3)]


def main():
    kind, count = sys.argv[1], int(sys.argv[2])
    genome, color = KINDS[kind]
    rocks = drifter.Rocks()
    rng = random.Random()
    alien = AlienMCP()
    placed = 0
    while placed < count:
        if rng.random() < 0.75:
            sx, sy, sr, _ = rng.choices(SOURCES, [s[3] for s in SOURCES])[0]
            d, a = sr + abs(rng.gauss(0, 450)), rng.uniform(0, 2 * math.pi)
            x, y = sx + d * math.cos(a), sy + d * math.sin(a)
        else:
            x, y = rng.uniform(0, W), rng.uniform(0, H)
        if not (20 < x < W - 20 and 20 < y < H - 20) or rocks.nearest(x, y)[0] < 15:
            continue
        alien.call("create_seed", {"genome_file_path": os.path.join(ROOT, genome), "color": color,
                                   "x": round(x, 1), "y": round(y, 1), "free_energy": True})
        placed += 1
    print(f"placed {placed} {kind}")


if __name__ == "__main__":
    main()
