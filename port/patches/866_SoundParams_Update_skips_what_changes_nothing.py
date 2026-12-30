"""SoundParams: a playing sound's update returns at once when it would change nothing (see port/REPAIRS.md #866).

A fix of an original inefficiency, the owner's decision (2026-12-29), not a recovery repair: the Quest game does the
same. Found by floralys.

The audio manager updates every playing sound each frame. That update reads the sound's place in the world and then:
  * with no occlusion group, or an occlusion interval of zero or less, it returns: the place was read for nothing;
  * between two occlusion tests it writes the "occlusion" parameter of the sound: the last value moved toward the new
    one by the share of the interval that has passed. When the last test found the same value as the one before, that
    is the last value again, the number the parameter already holds: the frame of a test always writes the last value
    itself (the share is 0 then), and the first value is written when the sound starts.
Reading the place is a call into the engine and writing the parameter is a call into the audio engine, both for every
sound in every frame.

The repair returns before either call in exactly those cases: no occlusion group, an interval of zero or less, or no
test due while the value and the last value are equal. A test that is due, and a value still on its way to a new one,
run as before. What a player hears does not change: every write that is skipped would have written the number the
parameter holds. With -recomp-original-performance (PortSenseRepairs.Original of #867) the update runs as before.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from _lib import read, write, path

N = 866
TAG = f'// REPAIRED (port/REPAIRS.md #{N})'
P = 'Footlong/Footlong/SoundParams.cs'
if not os.path.exists(path(P)):
    print(f'{N}: SoundParams not in this tree - nothing to do'); sys.exit(0)
s = read(P)
if TAG in s:
    print(f'{N}: already applied'); sys.exit(0)
found = list(re.finditer(r'(?m)^(?P<i>[ \t]+)public virtual void Update\(EventInstance \w+\)[ \t]*\r?\n(?P=i)\{[ \t]*\r?\n', s))
if len(found) != 1:
    raise SystemExit(f'{N}: expected one Update of a playing sound, found {len(found)}')
m = found[0]
body = s[m.end():s.find('\n' + m['i'] + '}', m.end())]
# the method is the one this repair was written for: one occlusion group test, one interval test, one write
need = {'OcclusionGroup == AudioOcclusionGroup.None': 1, 'setParameterByName("occlusion"': 1, '_occlusionLastTime': 2,
        '_occlusionLastValue': 2, 'GetOcclusionFromPlayer(': 1}
for text, count in need.items():
    if body.count(text) != count:
        raise SystemExit(f'{N}: the update is not as expected ({text!r}: {body.count(text)}, not {count}): read it before repairing')
for name in ('OcclusionInterval', '_occlusionValue', '_occlusionLastValue', '_occlusionLastTime', 'OcclusionGroup'):
    if not re.search(r'(?m)^\s+(?:public|private) (?:float|AudioOcclusionGroup) ' + name + r'\b', s):
        raise SystemExit(f'{N}: no field {name}')
nl = '\r\n' if '\r\n' in s else '\n'
i = m['i'] + '\t'
lines = [f'{i}{TAG}: nothing to do without an occlusion group or an interval, and between two tests',
         f'{i}// while the value does not move: the write would write the number the parameter holds',
         f'{i}if (!Footlong.AI.PortSenseRepairs.Original && (OcclusionGroup == AudioOcclusionGroup.None || !(0f < OcclusionInterval)',
         f'{i}\t|| (!(OcclusionInterval < Time.time - _occlusionLastTime) && _occlusionValue == _occlusionLastValue)))',
         f'{i}{{',
         f'{i}\treturn;',
         f'{i}}}']
s = s[:m.end()] + nl.join(lines) + nl + s[m.end():]
write(P, s)
print(f'{N}: SoundParams.Update returns when it would change nothing ({len(lines)} lines added)')
