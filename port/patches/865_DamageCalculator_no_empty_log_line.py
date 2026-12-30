"""DamageCalculator: a bullet hit on an enemy no longer writes an empty log line (see port/REPAIRS.md #865).

A fix of an original inefficiency, the owner's decision (2026-12-29), not a recovery repair: the Quest game does the
same. Found by floralys.

The ballistic damage calculation for an enemy writes one log line with no text for every hit that passes the damage
threshold. A log line is not free: the engine formats it, the game's own log watcher takes it and writes it to the
game's log file, and the engine writes it to its own. In a fight that is one such line for every bullet and pellet
that lands. The line says nothing, so nothing reads it.

The repair does not write the line. The calculation around it is untouched: no value depends on the line. With
-recomp-original-performance on the command line (PortSenseRepairs.Original of #867) the line is written as before.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from _lib import read, write, path

N = 865
TAG = f'// REPAIRED (port/REPAIRS.md #{N})'
P = 'Footlong/Footlong/DamageCalculator.cs'
if not os.path.exists(path(P)):
    print(f'{N}: DamageCalculator not in this tree - nothing to do'); sys.exit(0)
s = read(P)
if TAG in s:
    print(f'{N}: already applied'); sys.exit(0)
found = list(re.finditer(r'(?m)^(?P<i>[ \t]+)Debug\.Log\(""\);[ \t]*(?=\r?$)', s))
if len(found) != 1:
    raise SystemExit(f'{N}: expected one empty log line, found {len(found)}')
m = found[0]
head = s.rfind('CalculateBallisticSosigDamage(', 0, m.start())
other = max(s.rfind(n, 0, m.start()) for n in ('CalculateShockwaveSosigDamage(', 'CalculateBallisticPlayerDamage('))
if head < 0 or other > head:
    raise SystemExit(f'{N}: the empty log line is not in the ballistic damage calculation for an enemy')
nl = '\r\n' if '\r\n' in s else '\n'
s = (s[:m.start()] + f'{m["i"]}if (Footlong.AI.PortSenseRepairs.Original) {TAG}: the log line with no text is written only on the switch{nl}'
     f'{m["i"]}{{{nl}{m["i"]}\tDebug.Log("");{nl}{m["i"]}}}' + s[m.end():])
write(P, s)
print(f'{N}: DamageCalculator: the empty log line of a hit is written only on the switch')
