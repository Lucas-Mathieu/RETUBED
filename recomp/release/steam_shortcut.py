"""RETUBED as a non-Steam game in Steam: the window's "Add to Steam" (gui.py steam ...).

Steam keeps its non-Steam games in <Steam>\\userdata\\<account id>\\config\\shortcuts.vdf, a binary key-value file:
  0x00 name 0x00 ... 0x08    a map (its entries, then 0x08)
  0x01 name 0x00 text 0x00   a string (UTF-8)
  0x02 name 0x00 int32       a 32-bit number, little-endian
  (0x03 float32, 0x06 color32, 0x07 uint64 and 0x0A int64 are read and written back as they are)
and the file ends with 0x08 after the root map. The root map "shortcuts" holds one map per game, named "0", "1", ...

The entry this module writes: AppName "RETUBED", Exe "<top>\\RETUBED.exe" (quoted, as Steam writes it), StartDir
<top>\\ (not quoted, a backslash at its end, as current Steam writes it; an entry's own StartDir is kept when it
names the same folder), icon the program itself (its icon is RETUBED's), LaunchOptions "--play" (the game at once, no
window), OpenVR 1 (Steam's "Include in VR Library"). An entry with the same program is updated in place, never added
twice. Every other entry is written back with the same keys, types, and values. The file is written through a
temporary file and a rename, and the file as it was is kept once as shortcuts.vdf.retubed-backup beside it (before
the first change only).

Steam reads the file when it starts and writes it from memory when it exits: a change made while Steam runs is lost.
add() refuses then, unless restart=True: Steam is asked to close the way it supports (steam.exe -shutdown), the file
is written once it has exited, and Steam is started again. Nothing is ever ended by force.

The Steam folder comes from HKCU\\Software\\Valve\\Steam\\SteamPath (read only); the user from config\\loginusers.vdf
("MostRecent" "1"), or every userdata folder with a config folder when that cannot be told.
Cover art (config\\grid) is not added.
"""
import os
import struct
import subprocess
import sys
import time
import zlib

NAME = 'RETUBED'
LAUNCH = '--play'
FILE = 'shortcuts.vdf'
BACKUP = 'shortcuts.vdf.retubed-backup'
STEAM_ID_BASE = 76561197960265728       # a SteamID64 less this is the account id (the userdata folder's name)

T_MAP, T_STR, T_INT, T_FLOAT, T_PTR, T_WSTR, T_COLOR, T_U64, T_END, T_I64 = 0, 1, 2, 3, 4, 5, 6, 7, 8, 10
FIXED = {T_INT: 4, T_FLOAT: 4, T_COLOR: 4, T_U64: 8, T_I64: 8}


class Damaged(Exception):
    """shortcuts.vdf could not be read: it is left as it is"""


class SteamRunning(Exception):
    """Steam runs and would overwrite the change when it exits"""


class NotClosed(Exception):
    """Steam was asked to close and did not within the time given"""


# ------------------------------------------------------------------------------------------------- the binary format
# A map is a list of [type, key, value] (key and string values as bytes, so nothing is changed by decoding); a map's
# value is such a list again; a fixed-size number keeps its raw bytes but T_INT, which is an int.

def parse(blob):
    """the root map of a shortcuts.vdf; Damaged when it is not one"""
    try:
        node, end = _map(blob, 0)
    except (IndexError, struct.error, ValueError) as e:
        raise Damaged(str(e) or 'cut short') from None
    if end != len(blob):
        raise Damaged('data after the end')
    return node


def _cstr(blob, i):
    j = blob.index(b'\x00', i)
    return blob[i:j], j + 1


def _map(blob, i):
    items = []
    while True:
        t = blob[i]
        i += 1
        if t == T_END:
            return items, i
        key, i = _cstr(blob, i)
        if t == T_MAP:
            val, i = _map(blob, i)
        elif t == T_STR:
            val, i = _cstr(blob, i)
        elif t == T_INT:
            val = struct.unpack_from('<i', blob, i)[0]
            i += 4
        elif t in FIXED:
            n = FIXED[t]
            if i + n > len(blob):
                raise ValueError('cut short')
            val = blob[i:i + n]
            i += n
        else:
            raise ValueError(f'unknown type {t} at {i - 1}')
        items.append([t, key, val])


def dump(node):
    out = bytearray()
    _dump(node, out)
    out.append(T_END)
    return bytes(out)


def _dump(items, out):
    for t, key, val in items:
        if b'\x00' in key:
            raise ValueError('a key with a zero byte')
        out.append(t)
        out += key + b'\x00'
        if t == T_MAP:
            _dump(val, out)
            out.append(T_END)
        elif t == T_STR:
            if b'\x00' in val:
                raise ValueError('a string with a zero byte')
            out += val + b'\x00'
        elif t == T_INT:
            out += struct.pack('<i', val)
        else:
            out += val


def get(items, key, default=None):
    """a value by its key, any case (Steam has written both "AppName" and "appname")"""
    k = key.lower().encode()
    for _t, kk, v in items:
        if kk.lower() == k:
            return v
    return default


def put(items, t, key, val):
    """set a value, in place when the key is there (any case), else at the end"""
    k = key.lower().encode()
    for it in items:
        if it[1].lower() == k:
            it[0], it[2] = t, val
            return
    items.append([t, key.encode(), val])


def text(v):
    return v.decode('utf-8', 'replace') if isinstance(v, bytes) else ''


def same_exe(a, b):
    """two Exe values name the same program (quotes, case, and slashes aside)"""
    def norm(s):
        s = s.strip().strip('"').strip()
        return os.path.normcase(os.path.normpath(s)) if s else ''
    return bool(norm(a)) and norm(a) == norm(b)


def shortcut_id(exe, name):
    """the id Steam gives a non-Steam game: CRC-32 of the quoted program and the name, top bit set (as a signed
    32-bit number, the way "appid" is stored)"""
    v = (zlib.crc32((exe + name).encode('utf-8')) & 0xFFFFFFFF) | 0x80000000
    return struct.unpack('<i', struct.pack('<I', v))[0]


# ------------------------------------------------------------------------------------------------- one file
def entries(root):
    """the "shortcuts" map of a parsed file (made when missing)"""
    for t, key, val in root:
        if t == T_MAP and key.lower() == b'shortcuts':
            return val
    val = []
    root.append([T_MAP, b'shortcuts', val])
    return val


def read(path):
    """the parsed file, or a new empty one when there is none; Damaged when it cannot be read"""
    if not os.path.exists(path):
        return [[T_MAP, b'shortcuts', []]]
    with open(path, 'rb') as f:
        blob = f.read()
    if not blob:
        return [[T_MAP, b'shortcuts', []]]
    return parse(blob)


def find(path, exe):
    """the entry of that program in the file, or None (Damaged when the file cannot be read)"""
    for t, _k, val in entries(read(path)):
        if t == T_MAP and same_exe(text(get(val, 'Exe', b'')), exe):
            return val
    return None


def fields(top):
    """Exe and StartDir as current Steam writes them: the program quoted, the folder not, with a backslash at its end
    (its own entries; sortas, which it writes empty after FlatpakAppID, is left out here)"""
    top = os.path.normpath(top)
    return '"' + os.path.join(top, 'RETUBED.exe') + '"', os.path.join(top, '')


def write_entry(path, top):
    """RETUBED's entry in that shortcuts.vdf: updated in place when one with the same program is there, else added.
    Returns 'added' or 'updated'. The file as it was is kept once beside it; Damaged leaves everything as it is."""
    root = read(path)
    items = entries(root)
    exe, start = fields(top)
    icon = os.path.join(top, 'RETUBED.exe')
    entry = None
    for t, _k, val in items:
        if t == T_MAP and same_exe(text(get(val, 'Exe', b'')), exe):
            entry = val
            break
    how = 'updated'
    if entry is None:
        how = 'added'
        used = {k for _t, k, _v in items}
        n = 0
        while str(n).encode() in used:
            n += 1
        entry = [[T_INT, b'appid', shortcut_id(exe, NAME)], [T_STR, b'AppName', NAME.encode()],
                 [T_STR, b'Exe', b''], [T_STR, b'StartDir', b''], [T_STR, b'icon', b''], [T_STR, b'ShortcutPath', b''],
                 [T_STR, b'LaunchOptions', b''], [T_INT, b'IsHidden', 0], [T_INT, b'AllowDesktopConfig', 1],
                 [T_INT, b'AllowOverlay', 1], [T_INT, b'OpenVR', 1], [T_INT, b'Devkit', 0],
                 [T_STR, b'DevkitGameID', b''], [T_INT, b'DevkitOverrideAppID', 0], [T_INT, b'LastPlayTime', 0],
                 [T_STR, b'FlatpakAppID', b''], [T_MAP, b'tags', []]]
        items.append([T_MAP, str(n).encode(), entry])
    put(entry, T_STR, 'AppName', NAME.encode())
    put(entry, T_STR, 'Exe', exe.encode('utf-8'))
    if not same_exe(text(get(entry, 'StartDir', b'')), start):
        put(entry, T_STR, 'StartDir', start.encode('utf-8'))     # else its own form (quoted or not) stays
    put(entry, T_STR, 'icon', icon.encode('utf-8'))
    put(entry, T_STR, 'LaunchOptions', LAUNCH.encode())
    put(entry, T_INT, 'OpenVR', 1)
    blob = dump(root)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    backup = os.path.join(folder, BACKUP)
    if os.path.exists(path) and not os.path.exists(backup):
        with open(path, 'rb') as f, open(backup + '.tmp', 'wb') as g:
            g.write(f.read())
        os.replace(backup + '.tmp', backup)
    tmp = path + '.retubed-tmp'
    with open(tmp, 'wb') as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return how


# ------------------------------------------------------------------------------------------------- Steam on this PC
def steam_root():
    """Steam's folder (HKCU\\Software\\Valve\\Steam\\SteamPath, read only), or None"""
    if os.name != 'nt':
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            p = winreg.QueryValueEx(k, 'SteamPath')[0]
    except OSError:
        return None
    p = os.path.normpath(str(p or ''))
    return p if p and os.path.isdir(p) else None


def text_vdf(s):
    """a text VDF ("key" "value" and "key" { ... }) as nested dicts; keys as written"""
    toks, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
        elif c == '/' and s.startswith('//', i):
            j = s.find('\n', i)
            i = n if j < 0 else j
        elif c in '{}':
            toks.append(c)
            i += 1
        elif c == '"':
            j, buf = i + 1, []
            while j < n and s[j] != '"':
                if s[j] == '\\' and j + 1 < n:
                    j += 1
                buf.append(s[j])
                j += 1
            toks.append(('s', ''.join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in '{}"':
                j += 1
            toks.append(('s', s[i:j]))
            i = j
    stack = [{}]
    k = None
    for t in toks:
        if t == '{':
            d = {}
            if k is not None:
                stack[-1][k] = d
            stack.append(d)
            k = None
        elif t == '}':
            if len(stack) > 1:
                stack.pop()
            k = None
        elif k is None:
            k = t[1]
        else:
            stack[-1][k] = t[1]
            k = None
    return stack[0]


def user_ids(root):
    """the userdata folders to change: the most recent user's, else every one with a config folder"""
    udata = os.path.join(root, 'userdata')
    try:
        with open(os.path.join(root, 'config', 'loginusers.vdf'), encoding='utf-8', errors='replace') as f:
            users = text_vdf(f.read())
    except OSError:
        users = {}
    users = next((v for k, v in users.items() if k.lower() == 'users' and isinstance(v, dict)), {})
    for sid, u in users.items():
        if isinstance(u, dict) and any(k.lower() == 'mostrecent' and str(v) == '1' for k, v in u.items()):
            try:
                acc = str(int(sid) - STEAM_ID_BASE)
            except ValueError:
                continue
            if os.path.isdir(os.path.join(udata, acc)):
                return [acc]
    try:
        names = sorted(os.listdir(udata))
    except OSError:
        return []
    return [n for n in names if n.isdigit() and n != '0' and os.path.isdir(os.path.join(udata, n, 'config'))]


def files(root):
    return [os.path.join(root, 'userdata', u, 'config', FILE) for u in user_ids(root)]


def running():
    """steam.exe runs (for this Windows user or any)"""
    if os.name != 'nt':
        return False
    try:
        r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq steam.exe', '/FO', 'CSV', '/NH'], capture_output=True,
                           text=True, errors='replace', timeout=20, creationflags=0x08000000)    # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError):
        return False
    return '"steam.exe"' in r.stdout.lower()


def _start(cmd):
    # detached, with no handle of ours: the window reads this process's output to its end
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, creationflags=0x00000008 | 0x00000200 if os.name == 'nt' else 0)


class Steam:
    """Steam on this PC; tests give their own folder and stand-ins for the process calls"""

    def __init__(self, root=None, is_running=None, start=None, sleep=None, clock=None):
        self.root = root
        self.is_running = is_running or running
        self.start = start or _start
        self.sleep = sleep or time.sleep
        self.clock = clock or time.monotonic

    @classmethod
    def here(cls):
        return cls(steam_root())

    def found(self):
        return bool(self.root) and os.path.isdir(self.root)

    def state(self, top):
        """{"found", "added", "running"}: added when every user file to change has RETUBED (this program) in it"""
        if not self.found():
            return {'found': False, 'added': False, 'running': False}
        paths = files(self.root)
        exe = fields(top)[0]
        added = bool(paths)
        for p in paths:
            try:
                added = added and find(p, exe) is not None
            except (OSError, Damaged):
                added = False
        return {'found': True, 'added': added, 'running': not added and bool(self.is_running())}

    def close(self, wait=60.0):
        """ask Steam to close (steam.exe -shutdown) and wait for it to exit; NotClosed when it does not in time"""
        self.start([os.path.join(self.root, 'steam.exe'), '-shutdown'])
        end = self.clock() + wait
        while self.is_running():
            if self.clock() > end:
                raise NotClosed()
            self.sleep(1.0)
        self.sleep(2.0)          # its files are written as it exits

    def add(self, top, restart=False, say=None):
        """RETUBED's entry in every user file to change. SteamRunning when Steam runs and restart is False; with
        restart, Steam is closed first and started again after. Returns {"how": [...], "restarted": bool}."""
        say = say or (lambda *_: None)
        paths = files(self.root) if self.found() else []
        if not paths:
            raise FileNotFoundError('no Steam user')
        for p in paths:          # Damaged (with the file's path) before Steam is closed or anything written
            try:
                read(p)
            except Damaged:
                raise Damaged(p) from None
        was = bool(self.is_running())
        if was and not restart:
            raise SteamRunning()
        if was:
            say('closing')
            self.close()
        how = [write_entry(p, top) for p in paths]
        if was:
            say('starting')
            self.start([os.path.join(self.root, 'steam.exe')])
        return {'how': how, 'restarted': was}


if __name__ == '__main__':
    sys.exit('used by gui.py steam')
