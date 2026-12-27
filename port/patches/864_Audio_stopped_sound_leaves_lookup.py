"""Audio: a sound that stopped leaves the lookup of started sounds (see port/REPAIRS.md #864).

A fix of an original fault, the owner's decision (2026-12-26), not a recovery repair: the Quest game has the fault too.
Found and reported by floralysak.

The game keeps every sound it starts in a lookup keyed by the sound's event instance. The handler of the audio engine's
"stopped" notice finds the sound there, marks it finished, lowers the count of active events, and calls the sound's
stopped handlers. Nothing takes a sound out of the lookup: the machine code comparison sweep (2026-12-25) matched every
method that touches the lookup (the per-frame update, the start of a sound, the notice's handler and its queued action,
pause, resume, and a sound's own stop) and none of them removes an entry. The per-frame update walks the whole lookup
and updates each entry's parameters, finished or not, and for a sound with an occlusion group that update casts a ray
to the player's head every occlusion interval. The lookup lives as long as the game runs, so the cost of a frame grows
with every sound played since the start: measured here at about 0.15 ms a frame for each 1,000 finished sounds with
occlusion (2026-12-26, a desktop window, 4,000 sounds, a straight line).

The repair: the queued action of the "stopped" notice removes the sound from the lookup as soon as it has found it,
before it marks it finished. The action runs from the queue the per-frame update drains after its walk, so nothing is
removed during a walk. A stopped event instance was released when it started, so it does not play again, and its
parameters, pause, and resume no longer mean anything. What a player sees and hears does not change.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from _lib import read, write, path

N = 864
TAG = f'// REPAIRED (port/REPAIRS.md #{N})'
P = 'Footlong/Audio.cs'
if not os.path.exists(path(P)):
    print(f'{N}: Audio not in this tree - nothing to do'); sys.exit(0)
s = read(P)
if TAG in s:
    print(f'{N}: already applied'); sys.exit(0)
if re.search(r'_soundsLookup\.Remove\(', s):
    raise SystemExit(f'{N}: the lookup already has a removal: read the game\'s change before repairing')
found = list(re.finditer(
    r'(?m)^(?P<i>[ \t]+)if \((?P<recv>[\w<>.]+)\._soundsLookup\.TryGetValue\((?P<key>\w+), out (?P<val>\w+)\)\)[ \t]*\r?\n'
    r'(?P=i)\{[ \t]*\r?\n', s))
if len(found) != 1:
    raise SystemExit(f'{N}: expected one lookup of a stopped sound, found {len(found)}')
m = found[0]
if 'EVENT_CALLBACK_TYPE.STOPPED' not in s[max(0, m.start() - 600):m.start()]:
    raise SystemExit(f'{N}: the lookup is not in the stopped notice\'s handler')
nl = '\r\n' if '\r\n' in s else '\n'
line = f'{m["i"]}\t{m["recv"]}._soundsLookup.Remove({m["key"]}); {TAG}: a stopped sound leaves the lookup{nl}'
s = s[:m.end()] + line + s[m.end():]
write(P, s)
print(f'{N}: Audio: a stopped sound leaves the lookup (1 line added)')
