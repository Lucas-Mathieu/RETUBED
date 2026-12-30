"""UpdateSensorsSystem: what is the same for every target is worked out once for a sensor (see port/REPAIRS.md #868).

A fix of an original inefficiency, the owner's decision (2026-12-29), not a recovery repair. Found by floralys, whose
own fix of it gave the idea: this one is written anew for the game's source.

Each frame every sensor (an enemy's eyes and ears, a turret, a mine) goes through every thing that can be sensed and
writes an observation for those in range and inside its cone. For every single target the job
  * looks up the sensor's own parent again, to skip the sensor's own body, and
  * inverts the sensor's transform again for the cone test.
Neither depends on the target. On the Quest this job is compiled to native code by Burst, where the cost is small. A PC
build runs it as plain C#, where a component lookup and a 4x4 inverse for every pair of sensor and target are the bulk
of the job, and the main thread waits for the job each frame.

The repair adds a second form of the job's step beside the game's own. The patch makes it from the game's step itself,
so its arithmetic is the game's text, and changes two places in it: the parent is read once before the targets, and the
cone test takes the inverse from a holder that is filled when the first target needs it. The targets, their order, the
arithmetic, and the use of the random numbers are the game's. (A step written anew gave the same observations but for
the last digit of a ray's length and direction in about 1 step of 5,000: the same arithmetic compiled from other
source text rounds its intermediate values at other places. Made from the game's own text it does not.) The cone test
with a ready inverse is made from the game's cone test in the same way. None of that text is repeated here.

Switches: PortSenseRepairs of #867. With -recomp-original-performance the game's own step runs. With the developer's check
on, both run for every sensor from the same random state, and their observations and the random state they leave are
compared byte for byte (SightsChecked, SightsDiffered).
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from _lib import read, write, path, _block_end

N = 868
TAG = f'// REPAIRED (port/REPAIRS.md #{N})'
P = 'FootlongAI/Footlong/AI/UpdateSensorsSystem.cs'
if not os.path.exists(path(P)):
    print(f'{N}: UpdateSensorsSystem not in this tree - nothing to do'); sys.exit(0)
s = read(P)
if TAG in s:
    print(f'{N}: already applied'); sys.exit(0)
if 'class PortSenseRepairs' not in read('FootlongAI/Footlong/AI/CortexQuery_4.cs'):
    raise SystemExit(f'{N}: needs repair #867 (PortSenseRepairs)')
nl = '\r\n' if '\r\n' in s else '\n'

# the game's cone test, and a form of it that takes the inverse ready
m = re.search(r'(?m)^(?P<i>[ \t]+)private static bool CheckSensorShape\(float4x4 (?P<cone>\w+), float (?P<h>\w+), float (?P<v>\w+), float3 (?P<p>\w+)\)[ \t]*\r?\n(?P=i)\{', s)
if not m:
    raise SystemExit(f'{N}: no cone test')
end = _block_end(s, s.index('{', m.end() - 1))
cone = s[m.start():end]
inv = re.findall(r'(?m)^[ \t]+float4x4 (\w+) = math\.inverse\(' + m['cone'] + r'\);[ \t]*\r?\n', cone)
if len(inv) != 1 or cone.count(m['cone']) != 2 or cone.count('math.inverse') != 1:
    raise SystemExit(f'{N}: the cone test does not invert its transform exactly once: read it before repairing')
if not re.search(r'if \(!\(\(360f <= ' + m['h'] + r'\) & \(180f <= ' + m['v'] + r'\)\)\)', cone):
    raise SystemExit(f'{N}: the cone test does not start with the full-circle test: read it before repairing')
ready = re.sub(r'(?m)^[ \t]+float4x4 \w+ = math\.inverse\(' + m['cone'] + r'\);[ \t]*\r?\n', '', cone)
ready = ready.replace(f'CheckSensorShape(float4x4 {m["cone"]},', f'CheckSensorShapeInverted(float4x4 {inv[0]},', 1)
ready = f'{m["i"]}{TAG}: the game\'s cone test with the sensor\'s transform already inverted (made from it by the patch){nl}' + ready
s = s[:end] + nl + nl + ready + s[end:]

# the game's step keeps its body under another name; the new step chooses
STEP = (r'(?m)^(?P<i>[ \t]+)private unsafe void Execute\(in AISensor \w+, in SensorCortex \w+, in LocalToWorld \w+, '
        r'ref DynamicBuffer<Observation> \w+, Entity \w+\)[ \t]*\r?\n')
m = re.search(STEP, s)
if not m or len(re.findall(STEP, s)) != 1:
    raise SystemExit(f'{N}: no step of the sensor job (or more than one)')
body_end = _block_end(s, s.index('{', m.end()))
body = s[m.end():body_end]
for text in ('ParentAccess.TryGetComponent(', 'CheckSensorShape(', 'Target.TryGetComponent(', 'ChildAccess.TryGetBuffer(',
             'ShapeAccess.TryGetComponent(', 'EventAccess.TryGetComponent(', 'SamplePointOnSurface(ref', 'MatchesIgnoreFilter('):
    if body.count(text) != 1:
        raise SystemExit(f'{N}: the step is not as expected ({text!r}: {body.count(text)}): read it before repairing')
if body.count('events.Add(') != 2 or body.count('new RaycastCommand(') != 1:
    raise SystemExit(f'{N}: the step does not add its observations as expected: read it before repairing')
i = m['i']
s = s[:m.start()] + s[m.start():m.end()].replace('private unsafe void Execute(', 'private unsafe void ExecuteOriginal(') + s[m.end():]
at = s.index('private unsafe void ExecuteOriginal(')
at = _block_end(s, s.index('{', at))
# the second form: the game's step, with the parent read once and the inverse kept
step = s[m.start():at]
step = step.replace('private unsafe void ExecuteOriginal(', 'private unsafe void ExecuteOnceASensor(', 1)
names = re.search(r'ExecuteOnceASensor\(in AISensor (?P<sensor>\w+), in SensorCortex \w+, in LocalToWorld (?P<from>\w+), ref DynamicBuffer<Observation> \w+, Entity (?P<me>\w+)\)', step)
par = re.search(r'(?m)^(?P<i>[ \t]+)if \(!ParentAccess\.TryGetComponent\(' + names['me'] + r', out (?P<out>\w+)\)\)[ \t]*\r?\n', step)
cone_call = re.search(r'if \(CheckSensorShape\((?P<args>\w+, \w+, \w+, \w+)\)\)', step)
first = re.search(r'(?m)^(?P<i>[ \t]+)LayerMask \w+ = ' + names['sensor'] + r'\.LayerMask;[ \t]*\r?\n', step)
if not (names and par and cone_call and first):
    raise SystemExit(f'{N}: the step\'s parent lookup, cone test, or first line is not as expected: read it before repairing')
step = step.replace(cone_call.group(0), f'if (CheckSensorShapeOnce(ref portInverted, ref portInverse, {cone_call["args"]}))', 1)
step = step.replace(par.group(0), f'{par["i"]}{par["out"]} = portParentOf; {TAG}: read once, before the targets{nl}{par["i"]}if (!portHasParent){nl}', 1)
first = re.search(r'(?m)^(?P<i>[ \t]+)LayerMask \w+ = ' + names['sensor'] + r'\.LayerMask;[ \t]*\r?\n', step)
hoist = [f'{TAG}: the sensor\'s parent, read once, and its inverted transform, made when the first target needs it',
         f'bool portHasParent = ParentAccess.TryGetComponent({names["me"]}, out Parent portParentOf);',
         'bool portInverted = false;', 'float4x4 portInverse = default;']
step = step[:first.start()] + ''.join(first['i'] + l + nl for l in hoist) + step[first.start():]
step = step.replace('[BurstCompile]' + nl, '', 1) if step.lstrip().startswith('[BurstCompile]') else step

new = f'''

{TAG}: the step the job runs. The game's own is ExecuteOriginal above, and ExecuteOnceASensor below is made from it.
private unsafe void Execute(in AISensor sensor, in SensorCortex cortex, in LocalToWorld fromTransform, ref DynamicBuffer<Observation> events, Entity sensorEnt)
{{
	if (PortSenseRepairs.Original)
	{{
		ExecuteOriginal(in sensor, in cortex, in fromTransform, ref events, sensorEnt);
		return;
	}}
	if (!PortSenseRepairs.Check)
	{{
		ExecuteOnceASensor(in sensor, in cortex, in fromTransform, ref events, sensorEnt);
		return;
	}}
	// a developer's check: both steps from the same random state, and what they add compared
	int start = events.Length;
	Unity.Mathematics.Random before = Random.Get();
	ExecuteOnceASensor(in sensor, in cortex, in fromTransform, ref events, sensorEnt);
	uint myRandom = Random.Get().state;
	NativeArray<Observation> mine = new NativeArray<Observation>(events.Length - start, Allocator.Temp);
	for (int n = 0; n < mine.Length; n++)
	{{
		mine[n] = events[start + n];
	}}
	events.ResizeUninitialized(start);
	Random.Set(before);
	ExecuteOriginal(in sensor, in cortex, in fromTransform, ref events, sensorEnt);
	NativeArray<Observation> games = new NativeArray<Observation>(events.Length - start, Allocator.Temp);
	for (int n = 0; n < games.Length; n++)
	{{
		games[n] = events[start + n];
	}}
	PortSenseRepairs.CompareSights(mine, games, myRandom, Random.Get().state);
	mine.Dispose();
	games.Dispose();
}}

{TAG}: the cone test with the sensor's inverted transform made once
private static bool CheckSensorShapeOnce(ref bool inverted, ref float4x4 inverse, float4x4 coneTransform, float horizontalAngle, float verticalAngle, float3 worldPoint)
{{
	if ((360f <= horizontalAngle) & (180f <= verticalAngle))
	{{
		return true;
	}}
	if (!inverted)
	{{
		inverse = math.inverse(coneTransform);
		inverted = true;
	}}
	return CheckSensorShapeInverted(inverse, horizontalAngle, verticalAngle, worldPoint);
}}'''
new = ''.join((i + l if l else '') + nl for l in new.split('\n')).rstrip('\r\n')
s = s[:at] + new + nl + nl + step + s[at:]
write(P, s)
print(f'{N}: the sensor job reads the parent and inverts the transform once for a sensor')
