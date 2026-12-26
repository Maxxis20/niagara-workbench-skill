#!/usr/bin/env python3
"""bench.py - the two benches tests.py runs on, with one interface:

    b.get(tag, *names) -> {name: value}    names: a Tuner slot (step, ku, ...), 'rec.<slot>', 'act' (the actuator's
                                            out), 'pv', 'spv' (the set value point), 'lp.<LoopPoint property>',
                                            'lvl<n>' (the actuator's in<n>, None when null), 'drvOk'
    b.set(tag, name, value)                 cmd, arm, sp, en, noise, gainF, dist, bad, lvl8 / lvl3 (None releases),
                                            a Tuner property (tMax, guard, ...), a LoopPoint property, I (offline only)
    b.run(seconds)                          offline: simulate; station: wait in real time
    b.restart_tuner(tag)                    offline: a new tuner object on the same slots; station: the Program's
                                            code set again (onStop, a new class instance, onStart reads its slots)

PIDTUNE_BENCH=offline (default; offline/Bench.java, built by offline/build.sh) or station (the running station:
the skill's nweb.py in this process, password in the environment variable named by NIA_STATION_PW_ENV, default
NIA_STATION_PW; host and port from NIA_STATION_HOST / NIA_WEB_PORT or ~/.niagara/config). Station = real time:
the LoopPoint integrates in real seconds, so no time-warp (factor 1); Programs tick every 0.5 s.
"""
import csv
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
MODE = os.environ.get('PIDTUNE_BENCH', 'offline')
CFG = json.load(open(os.path.join(HERE, 'loops.json')))
FOLDER = '/' + CFG['folder']


class Offline:
    name = 'offline (offline/Bench.java: the Programs\' own Java against stand-in classes, LoopPoint stand-in)'
    warp = 'simulated, 0.5 s steps'

    def __init__(self, loops):
        subprocess.run([os.path.join(HERE, 'offline', 'build.sh')], check=True)
        self.p = subprocess.Popen(['java', '-cp', os.path.join(HERE, 'offline', 'build'), 'Bench'],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.t = 0.0
        self.made = set()
        self.loops = {lp['tag']: lp for lp in loops}

    def _cmd(self, line):
        self.p.stdin.write(line + '\n')
        self.p.stdin.flush()
        r = self.p.stdout.readline().strip()
        if r.startswith('error'):
            raise RuntimeError('bench: %s -> %s' % (line, r))
        return r

    def ensure(self, tag, tune):
        if tag in self.made:
            return
        lp = self.loops[tag]
        m, p = lp['model'], lp['pid']
        kv = dict(m, sp=p['sp'], kp=p['kp'], ti=p['ti'], outLo=p['outLo'], outHi=p['outHi'], span=p['pvHi'] - p['pvLo'],
                  reverse=1 if p['reverse'] else 0, hold=1 if p.get('hold', True) else 0, group='G_' + lp.get('group', tag),
                  pvgate=1 if p.get('pvgate') else 0)
        kv.update(tune)
        self._cmd('loop %s %s' % (tag, ' '.join('%s=%s' % (k, v) for k, v in kv.items())))
        self.made.add(tag)

    def get(self, tag, *names):
        d = json.loads(self._cmd('get ' + ' '.join('%s.%s' % (tag, n) for n in names)))
        out = {n: d.get('%s.%s' % (tag, n)) for n in names}
        for n in names:
            if n.startswith('lvl') and out[n] is None:
                out[n] = None
        return out

    def set(self, tag, name, value):
        v = 'nan' if value is None else ('true' if value is True else 'false' if value is False else repr(float(value)))
        self._cmd('set %s.%s %s' % (tag, name, v))

    def run(self, s):
        self._cmd('run %s' % s)
        self.t += s

    def now(self):
        return self.t

    def restart_tuner(self, tag):
        self._cmd('restart ' + tag)

    def raw(self, tag, prog, slot, value):
        """G17: a client's write into a Program slot past its pins (offline only)."""
        v = (('true' if value else 'false') if isinstance(value, bool) else 'nan' if value != value else
             'inf' if value == float('inf') else '-inf' if value == float('-inf') else repr(float(value)))
        self._cmd('raw %s.%s.%s %s' % (tag, prog, slot, v))

    def reset(self, tag):
        self._cmd('reset ' + tag)

    def restart_prog(self, tag, prog):
        self._cmd('restartp %s %s' % (tag, prog))


class Station:
    warp = 'none (factor 1): the LoopPoint integrates in real seconds'

    def __init__(self, loops):
        import nweb
        self.nweb = nweb
        cfg = {}
        p = os.path.expanduser('~/.niagara/config')
        if os.path.exists(p):
            for line in open(p):
                if '=' in line and not line.lstrip().startswith('#'):
                    k, v = line.strip().split('=', 1)
                    cfg[k] = v
        host = os.environ.get('NIA_STATION_HOST', cfg.get('NIA_STATION_HOST'))
        port = os.environ.get('NIA_WEB_PORT', cfg.get('NIA_WEB_PORT', '443'))
        pw = os.environ.get(os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'))
        if not pw:
            raise SystemExit('bench: no station password in the environment')
        self.s = nweb.Station(host, port)
        self.s.login(os.environ.get('NIA_STATION_USER', 'admin'), pw)
        self.box = nweb.Box(self.s)
        self.name = STATION_NAME
        self.t0 = time.time()

    def ensure(self, tag, tune):
        pass

    def _bql(self, base, q):
        for i in range(3):
            try:
                return list(csv.reader(io.StringIO(self.s.bql(base, q).lstrip('\ufeff'))))
            except SystemExit:
                self.s.relogin()
                time.sleep(1)
        return list(csv.reader(io.StringIO(self.s.bql(base, q).lstrip('\ufeff'))))

    @staticmethod
    def _val(cell):
        v = cell.rsplit(' {', 1)[0].strip() if ' {' in cell else cell.strip()
        st = cell.rsplit(' {', 1)[1].rstrip('}') if ' {' in cell else 'ok'
        if 'null' in st:
            return None
        if v in ('true', 'false'):
            return v == 'true'
        for unit in (' %', ' °C', ' C'):
            v = v.replace(unit, '')
        try:
            return float(v.replace(',', ''))
        except ValueError:
            return v

    def get(self, tag, *names):
        tun = [n for n in names if '.' not in n and not n.startswith('lvl') and n not in ('act', 'pv', 'spv', 'drvOk')]
        rec = [n[4:] for n in names if n.startswith('rec.')]
        out = {}
        for prog, slots, pre in (('Tuner', tun + (['drv'] if 'drvOk' in names and 'drv' not in tun else []), ''), ('Rec', rec, 'rec.')):
            if not slots:
                continue
            rows = self._bql(self.tune_path(tag), 'select name, %s from program:Program where name = \'%s\''
                             % (', '.join(slots), prog))
            hdr, row = rows[0], rows[1]
            for i, sl in enumerate(slots):
                cell = row[i + 1]
                out[pre + sl] = self._val(cell)
                if sl == 'drv' and 'drvOk' in names:
                    out['drvOk'] = '{ok}' in cell
        loop = self.loop_path(tag)
        pts = {}
        if any(n in ('act', 'pv', 'spv') for n in names):
            for r in self._bql(loop, 'select slotPath, out from control:ControlPoint')[1:]:
                pts[r[0].rsplit('/', 1)[-1]] = self._val(r[1])
        m = self.points(tag)
        for n in ('act', 'pv', 'spv'):
            if n in names:
                out[n] = pts.get(m[n])
        for n in names:
            if n.startswith('lvl'):
                rows = self._bql(loop, 'select name, in%s from control:NumericWritable where name = \'%s\'' % (n[3:], m['act']))
                out[n] = self._val(rows[1][1])
            if n.startswith('lp.'):
                rows = self._bql(loop, 'select name, %s from kitControl:LoopPoint where name = \'%s\'' % (n[3:], m['lp']))
                out[n] = self._val(rows[1][1])
        return out

    # where a tag's loop and tuner are: the bench models; tests_dh.py overrides for the district heating copy
    def tune_path(self, tag):
        return '%s/Tune_%s' % (FOLDER, tag)

    def loop_path(self, tag):
        return '%s/Model_%s' % (FOLDER, tag)

    def points(self, tag):
        return {'act': 'Out', 'pv': 'Pv', 'spv': 'Sp', 'lp': 'Pid', 'en': 'Enable'}

    def set(self, tag, name, value):
        for i in range(3):          # a BOX session expires during a long wait: log in again, a new session, retry
            try:
                return self._set(tag, name, value)
            except self.nweb.BoxError as e:
                if 'Session' not in str(e) or i == 2:
                    raise
                self.renew()

    def renew(self):
        try:
            self.box.close()
        except Exception:
            pass
        self.s.relogin()
        self.box = self.nweb.Box(self.s)

    def _set(self, tag, name, value):
        loop, m, tune = self.loop_path(tag), self.points(tag), self.tune_path(tag)
        b = self.box
        if name == 'cmd':
            return b.invoke(tune + '/Cmd', 'set', str(value))
        if name == 'arm':
            return b.invoke(tune + '/Arm', 'set', 'true' if value else 'false')
        if name == 'sp':
            return b.invoke('%s/%s' % (loop, m['spv']), 'set', str(value))
        if name == 'en':
            return b.invoke('%s/%s' % (loop, m['en']), 'set', 'true' if value else 'false')
        if name in ('noise', 'gainF', 'dist'):
            return b.invoke('%s/%s' % (loop, name[0].upper() + name[1:]), 'set', str(value))
        if name == 'bad':
            return b.invoke('%s/Bad' % loop, 'set', 'true' if value else 'false')
        if name == 'lvl8':
            act = '%s/%s' % (loop, m['act'])
            return b.invoke(act, 'auto') if value is None else b.invoke(act, 'override', 'value=%s' % value)
        if name.startswith('lvl'):
            return b.set('%s/%s/in%s' % (loop, m['act'], name[3:]), 'null' if value is None else value)
        if name == 'cmdHeld':                      # the command point held at in8 (an override) with this value
            return b.invoke(tune + '/Cmd', 'auto') if not value else b.invoke(tune + '/Cmd', 'override', 'value=%s' % value)
        if name == 'fail':                         # a failing tick: actOrd to a BooleanWritable (a cast fails), and back
            if value:
                self._act = self._bql(tune, "select name, actOrd from program:Program where name = 'Tuner'")[1][1]
                return b.set('%s/Tuner/actOrd' % tune, 'station:|slot:%s/%s' % (loop, m['en']))
            return b.set('%s/Tuner/actOrd' % tune, self._act)
        if name == 'pvnan':                        # the model's PV point overridden with NaN (status ok), and released
            return b.set('%s/%s/in8' % (loop, m['pv']), 'nan' if value else 'null')
        if name == 'grp':                          # the group lock taken by another tag, and back to free
            return b.invoke('%s/Groups/G_%s' % (FOLDER, tag), 'set', 'OTHER' if value else '')
        if name == 'unbind':                       # the binding lost: pidOrd to a path that does not exist, and back
            if value:
                self._ord = self._bql(tune, "select name, pidOrd from program:Program where name = 'Tuner'")[1][1]
                return b.set('%s/Tuner/pidOrd' % tune, 'station:|slot:/PidTune/NoSuchLoop')
            return b.set('%s/Tuner/pidOrd' % tune, self._ord)
        if name in ('proportionalConstant', 'integralConstant', 'derivativeConstant', 'minimumOutput', 'maximumOutput'):
            return b.set('%s/%s/%s' % (loop, m['lp'], name), value)
        return b.set('%s/Tuner/%s' % (tune, name), value)

    def run(self, s):
        time.sleep(s)

    def now(self):
        return time.time() - self.t0

    def restart_tuner(self, tag):
        """The Program reloaded: onStop, a new instance of its class, onStart (init() reads the retained slots).
        Not a station restart (not tested)."""
        path = self.tune_path(tag) + '/Tuner'
        src = os.path.join(HERE, 'offline', 'station_src', 'station_tuner.java')
        os.makedirs(os.path.dirname(src), exist_ok=True)
        import tunelib
        open(src, 'w').write(tunelib.src('_common', 'io_station', 'TuneCore', 'PidTune'))
        r = subprocess.run([os.path.join(os.path.dirname(self.nweb.__file__), 'nia.sh'), 'web', '--password-env',
                            os.environ.get('NIA_STATION_PW_ENV', 'NIA_STATION_PW'), 'program', 'set', path, src],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError('program set: ' + r.stdout[-300:] + r.stderr[-300:])


STATION_NAME = 'station (Niagara 4.15, Workbench machine soft station, real time)'
STATION_WARP = Station.warp


def bench(loops):
    return Station(loops) if MODE == 'station' else Offline(loops)
