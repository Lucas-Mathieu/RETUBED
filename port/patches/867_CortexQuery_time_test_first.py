"""CortexQuery: a remembered thing is tested for a recent enough observation first (see port/REPAIRS.md #867).

A fix of an original inefficiency, the owner's decision (2026-12-29), not a recovery repair: the Quest game does the
same work. Found by floralys, whose own fix of it gave the idea: this one is written anew for the game's source.

Every enemy, turret, mine, and drone asks its memory several times each time it thinks: for new sounds, new events,
threats seen in the last two seconds, and weapons to pick up. Each question walks everything the memory holds. For
each remembered thing it first asks the entity store whether the thing still exists and is of the kind the question
wants, and only then looks at the thing's observations, keeping those that are old enough to have arrived and pass the
question's time filter. A thing with no such observation adds nothing to the answer. Every question in the game uses
one of two time filters on its own: "newer than the memory's last update" or "not older than N seconds". So for most
remembered things the entity store is asked for nothing: in a fight most of what an enemy remembers has no observation
that is new.

The repair: when the question's observation filter is one of those two, a thing is first tested for an observation
that has arrived and passes the filter's time test, from the newest back, by the observation's time alone. A thing
without one is left out at once. For a thing with one, everything runs as before. The answer is the same, in the same
order: a thing the test leaves out is one whose observations all fail the same two conditions the walk tests, so it
would have added nothing.

Switches (PortSenseRepairs, added by this repair, read by #865, #866, #868, and the kit's menu check too):
  -recomp-original-performance   on the command line: the game's own code paths, without the performance repairs.
  PortSenseRepairs.Check    a developer's check, set by a test: every question is asked both ways and the two
                            answers are compared byte for byte (QueriesChecked, QueriesDiffered).
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from _lib import read, write, path

N = 867
TAG = f'// REPAIRED (port/REPAIRS.md #{N})'
P = 'FootlongAI/Footlong/AI/CortexQuery_4.cs'
if not os.path.exists(path(P)):
    print(f'{N}: CortexQuery not in this tree - nothing to do'); sys.exit(0)
s = read(P)
if TAG in s:
    print(f'{N}: already applied'); sys.exit(0)
nl = '\r\n' if '\r\n' in s else '\n'


def one(pattern, what):
    found = list(re.finditer(pattern, s))
    if len(found) != 1:
        raise SystemExit(f'{N}: expected one {what}, found {len(found)}')
    return found[0]


def put(at, lines, indent):
    global s
    s = s[:at] + ''.join(indent + l + nl if l else nl for l in lines) + s[at:]


for name, fields in (('FreshObservation', '_lastTime'), ('InLastTime', '_maxTime')):
    f = read(f'FootlongAI/Footlong/AI/CortexQuery/{name}.cs')
    if not re.search(r'internal (?:readonly )?(?:double|float) ' + fields + r';', f):
        raise SystemExit(f'{N}: {name} has no field {fields}')
if not re.search(r'return this\._lastTime < evt\.Time;', read('FootlongAI/Footlong/AI/CortexQuery/FreshObservation.cs')):
    raise SystemExit(f'{N}: FreshObservation does not test "newer than its time": read it before repairing')
if not re.search(r'ElapsedTime - \(double\)this\._maxTime <= time;', read('FootlongAI/Footlong/AI/CortexQuery/InLastTime.cs')):
    raise SystemExit(f'{N}: InLastTime does not test "not older than its seconds": read it before repairing')

# 5. the developer's check in Run (done first: later insertions are above it)
m = one(r'(?m)^(?P<i>[ \t]+)job\.Run\(\);[ \t]*\r?\n(?P=i)return job\.Results;', 'run of the query')
i = m['i']
put(s.index('\n', m.start()) + 1, [
    f'if (PortSenseRepairs.Check && !PortSenseRepairs.Original) {TAG}: a developer\'s check: the game\'s own walk must give the same answer',
    '{',
    '\tJob again = JobInst;',
    '\tagain.Results = new QueryResults(world.UpdateAllocator.ToAllocator);',
    '\tagain._portOriginal = true;',
    '\tagain.Run();',
    '\tPortSenseRepairs.CompareQueries(job.Results, again.Results);',
    '\tagain.Results.Dispose();',
    '}'], i)

# 4. the test at the start of the walk's step
m = one(r'(?m)^(?P<i>[ \t]+)private void ProcessInst\(Entity (?P<ent>\w+), UnsafeList<Observation> (?P<obs>\w+), Entity \w+\)[ \t]*\r?\n(?P=i)\{[ \t]*\r?\n', 'step of the walk')
i, obs = m['i'] + '\t', m['obs']
body_at = m.end()
s = s[:m.start()] + m.group(0).replace('private void ProcessInst(', 'private unsafe void ProcessInst(') + s[m.end():]
body_at += len(' unsafe')
if not re.search(r'if \(!\(ElapsedTime < \w+\.Time\) && ObsFilter\.Include\(', s[body_at:]):
    raise SystemExit(f'{N}: the walk does not test "has arrived" and the observation filter together: read it before repairing')
put(body_at, [
    f'if (_portTimeTest != 0) {TAG}: a thing with no observation that has arrived and passes the filter\'s time test adds nothing below',
    '{',
    f'\tObservation* portObs = {obs}.Ptr;',
    f'\tint portAt = {obs}.Length - 1;',
    '\tfor (; portAt >= 0; portAt--)',
    '\t{',
    '\t\tdouble portTime = portObs[portAt].Time;',
    '\t\tif (!(ElapsedTime < portTime) && (_portTimeTest == 1 ? _portTimeFrom < portTime : _portTimeFrom <= portTime))',
    '\t\t{',
    '\t\t\tbreak;',
    '\t\t}',
    '\t}',
    '\tif (portAt < 0)',
    '\t{',
    '\t\treturn;',
    '\t}',
    '}'], i)

# 3. which time test the question's filter is, once for a walk
m = one(r'(?m)^(?P<i>[ \t]+)foreach \(KVPair<Entity, UnsafeList<Observation>> \w+ in Database\)[ \t]*\r?\n', 'walk of the memory')
i = m['i']
put(m.start(), [
    f'_portTimeTest = 0; {TAG}: 1 "newer than", 2 "not older than", 0 another filter (the walk as it was)',
    'if (!PortSenseRepairs.Original && !_portOriginal)',
    '{',
    '\tif (typeof(TObs) == typeof(FreshObservation))',
    '\t{',
    '\t\t_portTimeTest = 1;',
    '\t\t_portTimeFrom = UnsafeUtility.As<TObs, FreshObservation>(ref ObsFilter)._lastTime;',
    '\t}',
    '\telse if (typeof(TObs) == typeof(InLastTime))',
    '\t{',
    '\t\t_portTimeTest = 2;',
    '\t\t_portTimeFrom = Manager.WorldUnmanaged.Time.ElapsedTime - (double)UnsafeUtility.As<TObs, InLastTime>(ref ObsFilter)._maxTime;',
    '\t}',
    '}'], i)

# 2. the constructor sets the new fields
m = one(r'(?m)^(?P<i>[ \t]+)Sensor = sensor;[ \t]*\r?\n', 'end of the job\'s constructor')
put(m.end(), ['_portTimeTest = 0;', '_portTimeFrom = 0.0;', '_portOriginal = false;'], m['i'])

# 1. the fields
m = one(r'(?m)^(?P<i>[ \t]+)public Entity Sensor;[ \t]*\r?\n', 'Sensor field of the job')
put(m.end(), ['', f'{TAG}: the time test of the question\'s observation filter (see Execute), and the developer\'s check\'s second walk',
              'private int _portTimeTest;', '', 'private double _portTimeFrom;', '', 'internal bool _portOriginal;'], m['i'])

# 6. the switches
end = s.rstrip().rfind('}')
cls = f'''
	{TAG}: the switch of the performance repairs (#865 to #868, the kit's menu check), and a developer's check of #867 and #868
	public static class PortSenseRepairs
	{{
		/// <summary>-recomp-original-performance on the command line: the game's own code paths</summary>
		public static bool Original = Array.IndexOf(Environment.GetCommandLineArgs(), "-recomp-original-performance") >= 0;

		/// <summary>a developer's check, set by a test: both ways are run and what they give is compared</summary>
		public static bool Check;

		public static long QueriesChecked, QueriesDiffered, SightsChecked, SightsDiffered;

		internal static unsafe void CompareQueries(QueryResults mine, QueryResults games)
		{{
			System.Threading.Interlocked.Increment(ref QueriesChecked);
			bool same = mine._obs.Length == games._obs.Length && mine._indices.Length == games._indices.Length
				&& UnsafeUtility.MemCmp(mine._obs.GetUnsafeReadOnlyPtr(), games._obs.GetUnsafeReadOnlyPtr(), (long)mine._obs.Length * UnsafeUtility.SizeOf<Observation>()) == 0
				&& UnsafeUtility.MemCmp(mine._indices.GetUnsafeReadOnlyPtr(), games._indices.GetUnsafeReadOnlyPtr(), (long)mine._indices.Length * UnsafeUtility.SizeOf<Inds>()) == 0;
			if (!same && System.Threading.Interlocked.Increment(ref QueriesDiffered) <= 5)
			{{
				Debug.Log($"[Recomp] senses check: a question's answers differ: {{mine.Length}} things and {{mine.TotalEvents}} observations with the time test first, {{games.Length}} and {{games.TotalEvents}} without");
			}}
		}}

		internal static unsafe void CompareSights(NativeArray<Observation> mine, NativeArray<Observation> games, uint myRandom, uint gamesRandom)
		{{
			System.Threading.Interlocked.Increment(ref SightsChecked);
			bool same = mine.Length == games.Length && myRandom == gamesRandom
				&& UnsafeUtility.MemCmp(mine.GetUnsafeReadOnlyPtr(), games.GetUnsafeReadOnlyPtr(), (long)mine.Length * UnsafeUtility.SizeOf<Observation>()) == 0;
			if (!same && System.Threading.Interlocked.Increment(ref SightsDiffered) <= 5)
			{{
				string first = "";
				for (int n = 0; n < mine.Length && n < games.Length; n++)
				{{
					Observation a = mine[n];
					Observation b = games[n];
					if (UnsafeUtility.MemCmp(&a, &b, UnsafeUtility.SizeOf<Observation>()) != 0)
					{{
						first = $"; the first at {{n}}: same thing {{a.Entity == b.Entity}}, same part {{a.ObservedPart == b.ObservedPart}}, time {{a.Time:R}} | {{b.Time:R}}, falloff {{a.Falloff:R}} | {{b.Falloff:R}}, distance {{a.Command.distance:R}} | {{b.Command.distance:R}}, from ({{a.Command.from.x:R}}, {{a.Command.from.y:R}}, {{a.Command.from.z:R}}) | ({{b.Command.from.x:R}}, {{b.Command.from.y:R}}, {{b.Command.from.z:R}}), direction ({{a.Command.direction.x:R}}, {{a.Command.direction.y:R}}, {{a.Command.direction.z:R}}) | ({{b.Command.direction.x:R}}, {{b.Command.direction.y:R}}, {{b.Command.direction.z:R}})";
						break;
					}}
				}}
				Debug.Log($"[Recomp] senses check: a sensor's observations differ: {{mine.Length}} here, {{games.Length}} by the game's own code, random state {{myRandom}} and {{gamesRandom}}{{first}}");
			}}
		}}
	}}
'''.replace('\n', nl)
s = s[:end] + cls.lstrip('\r\n') + s[end:]
write(P, s)
print(f'{N}: CortexQuery tests a remembered thing for a recent enough observation first')
