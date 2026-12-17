#!/usr/bin/env python3
"""nweb.py - talk to a running Niagara 4 station over its web server (HTTPS), no Workbench, no browser.

Python 3 standard library only. Logs in the way the station's own login page does (SCRAM-SHA-256 against
/j_security_check/), keeps the session cookies for the one call, then reads, or writes through BOX, the JSON
transport the station's own browser pages (BajaScript) use: POST /box/.

Read:
  nweb.py [options] login                      log in, print the session's user and the landing page
  nweb.py [options] get PATH                   GET a path of the station's web server, print the body
  nweb.py [options] ord 'ORD'                  GET /ord?ORD  (e.g. 'station:|slot:/AddDemo/Sum|view:...')
  nweb.py [options] bql BASE 'QUERY'           run a BQL query under BASE (slot path), print the table as CSV
                                               e.g.  bql / "select slotPath, out from control:ControlPoint"
  nweb.py [options] points [BASE]              value and status of every component with an `out` under BASE
  nweb.py [options] watch BASE NAME,NAME.. [--seconds 60] [--every 5]   a table over time of those points' values
                                               (NAME: the slot name, or a path below BASE)
  nweb.py [options] wait PATH LOW HIGH [--hold 10] [--timeout 300]      wait until the value of PATH stays within
                                               LOW..HIGH for --hold seconds (a boolean: wait PATH true true);
                                               exit 1 at the timeout. Prints the samples.
  nweb.py [options] audit [N]                  the last N lines (30) of the station's audit history: who changed or
                                               invoked what, when (also what a click on a graphic did)
  nweb.py [options] tree [PATH] [--depth N]    the components under PATH: name, type, handle, display value
  nweb.py [options] read PATH                  one component: every slot with type and value, its links
  nweb.py [options] type TYPE...               the slots a type has (properties, actions, topics, inherited too),
                                               e.g. type kitControl:LoopPoint: what can be set and linked

Write (the station changes at once, no restart; `save` writes config.bog, a stop does too):
  nweb.py [options] invoke PATH ACTION [VALUE] invoke an action: invoke /Logic/Sp set 21.5 ; a struct argument as
                                               slot=value,slot=value ; no VALUE for actions without one
  nweb.py [options] set PATH/SLOT VALUE [--type T]   set a property: set /Logic/Pid/proportionalConstant 8 ;
                                               a status value's number directly: set /Logic/Sp/fallback 20
  nweb.py [options] add PARENT NAME TYPE [SLOT=VALUE ...]   add a component: add /Logic Mul kitControl:Multiply inB=3
  nweb.py [options] link SRC/SLOT DST/SLOT     link /Logic/Sum/out /Logic/Mul/inA   (the link sits on DST)
  nweb.py [options] unlink DST/SLOT            remove the links into that slot
  nweb.py [options] remove PATH                remove a component (or a dynamic slot)
  nweb.py [options] rename PATH NEWNAME
  nweb.py [options] apply GEN.bog PARENT [--replace]   add the components of a generated BOG under PARENT, then
                                               their links; --replace removes same-named ones first.
                                               --pace S: one component at a time, S s apart, each folder's links
                                               after its blocks (a build to watch); --show puts each folder's wire
                                               sheet on the screen before filling it (nia.sh show, then zoom out
                                               --zoom N, 2)
  nweb.py [options] pxview PATH NAME ORD       give the component at PATH a graphic: a Px view slot NAME showing the
                                               Px file ORD (file:^px/Plant.px, put there with station.sh put);
                                               again with the same NAME: replaced. A view is a slot among the
                                               component's children: a NAME taken by a child that is not a view is
                                               refused (it would replace that child and its links)
  nweb.py [options] save                       save the station (config.bog)
  nweb.py [options] box CHANNEL KEY 'JSON'     one raw BOX message, the answer as JSON (to explore)

Changes to a station that runs a building, and checks (own options after the verb; --help there):
  nweb.py [options] change propose|apply|undo|log ...   a list of changes with old values and flags first, writes
                                               only after a yes, read-back, change log, undo (nchange.py)
  nweb.py [options] commission FOLDER [--steps F] [--out DIR] [--pdf auto|local|workbench]   report of an equipment
                                               folder: points, links, alarms, schedules, test steps (ncommission.py)

Options:  --host H (or NIA_STATION_HOST)   --port P (NIA_WEB_PORT, 443)   --user U (NIA_STATION_USER, admin)
          --password-env NAME   name of an environment variable that holds the password (default: read one
                                line from stdin). The password is never taken from the command line and never
                                printed.
          --verify              check the TLS certificate (default: not checked; a fresh station has a
                                self-signed one)
Environment: NIA_HTTP_TIMEOUT   seconds per request (30). Raise it over a slow link (600 worked): a large apply
                                that times out leaves the plant half-applied; then apply again with --replace and
                                write back the operator values saved before the first try.
"""

import socket
import argparse
import base64
import csv
import hashlib
import hmac
import html
import http.cookiejar
import io
import json
import os
import re
import ssl
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

LOGIN_TYPE = 'application/x-niagara-login-support'


class Station:
    def __init__(self, host, port=443, verify=False, timeout=None):
        # NIA_HTTP_TIMEOUT: seconds per request (30); longer over a slow link, where a big apply batch can take minutes
        timeout = timeout or float(os.environ.get('NIA_HTTP_TIMEOUT', '30'))
        self.base = 'https://%s%s' % (host, '' if int(port) == 443 else ':%s' % port)
        ctx = ssl.create_default_context()
        if not verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(self.jar))
        self.timeout = timeout

    def request(self, path, data=None, ctype=None, headers=None):
        """-> (status, final url, body bytes). Redirects are followed, cookies kept."""
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        if ctype:
            req.add_header('Content-Type', ctype)
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                return r.status, r.geturl(), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.geturl(), e.read()

    # ---- login: the station's own page does exactly this (login/core/auth.min.js, ScramShaClient) ----
    def relogin(self):
        """Log in again with the credentials of the last login (a long test outlives the station's session)."""
        self.jar.clear()
        return self.login(*self._cred)

    def login(self, user, password):
        self._cred = (user, password)              # kept in memory for relogin only, never written or printed
        user_n = unicodedata.normalize('NFKC', user)
        pw = unicodedata.normalize('NFKC', password).encode('utf-8')
        self.request('/prelogin')
        self.request('/login', urllib.parse.urlencode({'j_username': user}).encode(),
                     'application/x-www-form-urlencoded')
        nonce = base64.b64encode(os.urandom(16)).decode()
        first_bare = 'n=%s,r=%s' % (user_n.replace('=', '=3D').replace(',', '=2C'), nonce)
        st, _, body = self.request('/j_security_check/',
                                   ('action=sendClientFirstMessage&clientFirstMessage=n,,' + first_bare).encode(),
                                   LOGIN_TYPE)
        server_first = body.decode('utf-8', 'replace').strip()
        if st != 200 or 'r=' not in server_first:
            raise SystemExit('nweb: login refused at the first step (HTTP %s): no such user, or the user is locked out' % st)
        f = dict(p.split('=', 1) for p in server_first.split(','))
        if not f['r'].startswith(nonce):
            raise SystemExit('nweb: the station answered with another nonce')
        salted = hashlib.pbkdf2_hmac('sha256', pw, base64.b64decode(f['s']), int(f['i']), 32)
        client_key = hmac.new(salted, b'Client Key', hashlib.sha256).digest()
        final_bare = 'c=biws,r=' + f['r']
        auth_msg = (first_bare + ',' + server_first + ',' + final_bare).encode()
        sig = hmac.new(hashlib.sha256(client_key).digest(), auth_msg, hashlib.sha256).digest()
        proof = base64.b64encode(bytes(a ^ b for a, b in zip(client_key, sig))).decode()
        st, _, body = self.request('/j_security_check/',
                                   ('action=sendClientFinalMessage&clientFinalMessage=%s,p=%s' % (final_bare, proof)).encode(),
                                   LOGIN_TYPE)
        server_final = body.decode('utf-8', 'replace').strip()
        if st != 200 or not server_final.startswith('v='):
            raise SystemExit('nweb: login refused (HTTP %s): wrong password?' % st)
        server_key = hmac.new(salted, b'Server Key', hashlib.sha256).digest()
        if base64.b64decode(server_final[2:]) != hmac.new(server_key, auth_msg, hashlib.sha256).digest():
            raise SystemExit('nweb: the station did not prove it knows the password (server signature wrong)')
        st, url, body = self.request('/j_security_check/')
        if '/login' in url or '/prelogin' in url:
            raise SystemExit('nweb: logged in, but the station sent the login page again (%s)' % url)
        return st, url, body

    def ord(self, ord_):
        return self.request('/ord?' + urllib.parse.quote(ord_, safe=":|/;=,'()*%$^~!@"))

    def bql(self, base, query):
        base = '/' + base.strip('/')
        st, url, body = self.ord('station:|slot:%s|bql:%s|view:file:ITableToCsv' % (base, query))
        if st != 200:
            raise SystemExit('nweb: BQL refused (HTTP %s): %s' % (st, body[:300].decode('utf-8', 'replace')))
        return body.decode('utf-8', 'replace')


def _src_path(src, by_handle):
    """Station path of a link source in a generated BOG: h:<handle> of a component of the file, or an absolute
    slot ord of a component already in the station (nbog.link_ext: a driver point, another plant)."""
    if src.startswith('h:'):
        return by_handle.get(src[2:])
    for pre in ('station:|slot:/', 'slot:/'):
        if src.startswith(pre):
            return '/' + src[len(pre):]
    return None


class BoxError(Exception):
    pass


STATUS_VALUE = {'baja:StatusNumeric': 'baja:Double', 'baja:StatusBoolean': 'baja:Boolean',
                'baja:StatusString': 'baja:String', 'baja:StatusEnum': 'baja:DynamicEnum'}


class Box:
    """BOX over HTTP: frames {p:'box', v, n, id, m:[{r, t:'rt', c: channel, k: key, b: body}]} posted to /box/.
    Values travel as "BSON": the BOG element as JSON, {nm:'p', n: name, t: 'module:Type', v: simple encoding,
    s: [child slots], f: flags, x: facets, h: handle}. Components are addressed by handle."""

    def __init__(self, station):
        self.st = station
        self.n = 0
        self.sid = None
        self.types = {}
        self.sid = self.frame([{'c': 'ssession', 'k': 'make', 'b': {}}])[0]
        r = self.frame([self._ss('makessc', scid='station', scts='box:ComponentSpaceSessionHandler', scarg='station:'),
                        self._ss('callssc', scid='station', sck='loadRoot', scarg=None)])
        self.readonly = r[0].get('isReadonly')
        self.root = r[1]['h']

    def frame(self, msgs):
        f = {'p': 'box', 'v': '2.3', 'n': self.n, 'm': [dict(m, r=i, t='rt') for i, m in enumerate(msgs)]}
        if self.sid:
            f['id'] = self.sid
        self.n += 1
        st, _, body = self.st.request('/box/', json.dumps(f).encode(), 'application/json')
        try:
            ms = json.loads(body)['m']
        except (ValueError, KeyError):
            raise BoxError('HTTP %s from /box/: %s' % (st, body[:200].decode('utf-8', 'replace')))
        out = []
        for m in ms:
            if m.get('t') == 'e':
                b = m.get('b') or {}
                raise BoxError(html.unescape(str(b.get('m') or 'the station refused %s/%s without a message (wrong type or value?)'
                                                 % (m.get('c'), m.get('k')))))
            out.append(m.get('b'))
        return out

    def _ss(self, key, **arg):
        return {'c': 'ssession', 'k': key, 'b': dict(arg, id=self.sid)}

    def call(self, key, arg):
        return self.frame([self._ss('callssc', scid='station', sck=key, scarg=arg)])[0]

    def sync(self, *ops):
        return self.call('syncTo', {'nm': 'sync', 'ver': 1.0, 'ops': list(ops)})

    def close(self):
        try:
            self.frame([self._ss('del')])
        except BoxError:
            pass

    # ---- addressing -----------------------------------------------------------------------------------------
    def walk(self, path):
        """-> (handle of the deepest component on the path, its path, its type, [(slot name, bson)] below it)."""
        parts = [p for p in path.split('/') if p]
        if not parts:
            return self.root, '/', 'baja:Station', []
        spi, o = [], 'slot:/'
        for i, p in enumerate(parts):
            spi.append({'o': o, 'sn': p})
            o += ('/' if i else '') + p
        r = self.call('loadSlotPath', {'spi': spi, 'bo': 'local:|station:|slot:/'})
        h, cpath, ctype, rest = self.root, '', 'baja:Station', []
        for e in r:
            v = e.get('v') or {}
            if v.get('h') and not rest:
                h, cpath, ctype = v['h'], cpath + '/' + e['n'], v.get('t')
            else:
                rest.append((e['n'], v))
        names = [e['n'] for e in r]
        rest += [(p, None) for p in parts[len(names):]]      # below a struct the station lists nothing more
        return h, cpath or '/', ctype, rest

    def handle(self, path):
        h, cpath, _, rest = self.walk(path)
        if rest:
            raise BoxError('%s is not a component (%s is one, below it: %s)' % (path, cpath, '/'.join(n for n, _ in rest)))
        return h

    def load(self, path, depth=0):
        """The component at path as BSON, slots loaded `depth` levels of child components deep."""
        h = self.handle(path)
        self.call('loadSlots', {'o': 'station:|slot:' + ('/' + path.strip('/')), 'd': depth})
        for ev in self.frame([self._ss('pollchgs')])[0] or []:
            for op in (ev.get('evs') or {}).get('ops', []):
                if op.get('nm') == 'l' and op.get('h') == h:
                    return op['b']
        raise BoxError('the station sent no slots for %s' % path)

    def contract(self, typespec):
        """Slots of a type, inherited ones included: [{st: p|a|t, n, f, v: default as BSON, from: declaring type}]."""
        if typespec not in self.types:
            self.types.update(self.frame([{'c': 'reg', 'k': 'loadTypes', 'b': {'t': [typespec], 'ec': True}}])[0])
        chain, t = [], typespec
        while t and t in self.types and t not in chain:
            chain.append(t)
            t = self.types[t].get('p')
            if t and t not in self.types:
                self.types.update(self.frame([{'c': 'reg', 'k': 'loadTypes', 'b': {'t': [t], 'ec': True}}])[0])
        out = []
        for t in reversed(chain):
            for c in self.types[t].get('c', []):
                out.append(dict(c, **{'from': t}))
        return out

    def slot_type(self, parent_type, name):
        for c in self.contract(parent_type):
            if c.get('n') == name and c.get('st') == 'p':
                return (c.get('v') or {}).get('t')
        return None

    # ---- writes -----------------------------------------------------------------------------------------------
    def invoke(self, path, action, value=None):
        h = self.handle(path)
        arg = {'h': h, 'a': action}
        if value is not None:
            d = self.call('getActionParameterDefault', {'h': h, 'a': action})
            if d is None:
                raise BoxError('action %s of %s takes no argument' % (action, path))
            arg['b'] = patch(strip(d), value)
        return self.call('invokeAction', arg)

    def set(self, path, value, typ=None):
        h, cpath, ctype, rest = self.walk(path)
        if not rest:
            raise BoxError('%s is a component: name the slot to set, e.g. %s/<slot>' % (path, path.rstrip('/')))
        names = [n for n, _ in rest]
        if typ is None:
            comp = self.load(cpath)
            node, t = comp, ctype
            for nm in names:                                   # slots still at their default are not in the load
                nxt = next((c for c in node.get('s', []) if c.get('n') == nm), None)
                t2 = (nxt or {}).get('t') or (self.slot_type(t, nm) if t else None)
                if nxt is None and t2 is None:
                    raise BoxError('%s [%s] has no slot %s (nweb.py type %s lists them)' % (cpath, ctype, '/'.join(names), ctype))
                t, node = t2, nxt or {}
            if t in STATUS_VALUE and str(value).lower() == 'null':     # release: status null, value left as it is
                self.sync({'nm': 's', 'h': h, 'n': '/'.join(names + ['status']), 'b': {'nm': 'p', 't': 'baja:Status', 'v': '40'}})
                return t + ' status null (released)'
            if t in STATUS_VALUE:                              # a status value: the number/boolean inside it,
                # value and status as two calls, the status only after the value was taken: in one batch the station
                # refused a value outside the facets but still set the status to ok (seen: in16 of a set value
                # became 0.0 {ok} and won over the fallback)
                self.sync({'nm': 's', 'h': h, 'n': '/'.join(names + ['value']),
                           'b': {'nm': 'p', 't': STATUS_VALUE[t], 'v': simple(STATUS_VALUE[t], value)}})
                self.sync({'nm': 's', 'h': h, 'n': '/'.join(names + ['status']), 'b': {'nm': 'p', 't': 'baja:Status', 'v': '0'}})
                return t + ' value, status ok'
            typ = t
        if typ is None:
            raise BoxError('cannot tell the type of %s: give --type module:Type' % path)
        self.sync({'nm': 's', 'h': h, 'n': '/'.join(names), 'b': {'nm': 'p', 't': typ, 'v': simple(typ, value)}})
        return typ

    def add(self, parent, name, bson):
        t = bson.get('t')
        if t and t != 'baja:Link':
            try:
                self.contract(t)
            except BoxError:
                pass
            if t not in self.types or self.types[t].get('isErr'):
                raise BoxError('no such type in this station: %s (module:Type, e.g. kitControl:Add)' % t)
        r = self.sync({'nm': 'a', 'h': self.handle(parent), 'n': name, 'b': bson})
        return (r[0] or {}).get('nn', name) if r else name

    def link(self, src, dst):
        """Link like Workbench: the station builds the link object (BOX makeLink), with a converter when the two
        slots differ in type (a baja:ConversionLink, e.g. StatusString -> String); then it is added to the
        target. A plain baja:Link between different types exists but does not work."""
        sp, ss = src.rstrip('/').rsplit('/', 1)
        dp, ds = dst.rstrip('/').rsplit('/', 1)
        sh, th = self.handle(sp or '/'), self.handle(dp or '/')
        try:
            b = strip(self.call('makeLink', {'s': sh, 'ss': ss, 't': th, 'ts': ds}))
        except BoxError:
            b = None
        if not b or not b.get('t'):
            b = {'nm': 'p', 't': 'baja:Link', 's': [{'nm': 'p', 'n': 'sourceOrd', 'v': 'h:' + sh},
                                                    {'nm': 'p', 'n': 'sourceSlotName', 'v': ss},
                                                    {'nm': 'p', 'n': 'targetSlotName', 'v': ds}]}
        return self.add(dp or '/', 'Link?', b)

    def links_into(self, dst):
        dp, ds = dst.rstrip('/').rsplit('/', 1)
        out = []
        for c in self.load(dp or '/').get('s', []):
            if c.get('t') in ('baja:Link', 'baja:ConversionLink'):      # nweb.py link makes the second kind
                f = {x['n']: x.get('v') for x in c.get('s', [])}
                if f.get('targetSlotName') == ds:
                    out.append(c['n'])
        return dp or '/', out

    def remove(self, path):
        pp, nm = path.rstrip('/').rsplit('/', 1)
        self.sync({'nm': 'v', 'h': self.handle(pp or '/'), 'n': nm})

    def rename(self, path, new):
        pp, nm = path.rstrip('/').rsplit('/', 1)
        self.sync({'nm': 'r', 'h': self.handle(pp or '/'), 'o': nm, 'n': new})

    def exists(self, path):
        try:
            self.handle(path)
            return True
        except BoxError:
            return False

    def apply(self, gen_path, parent, replace=False, log=print, pace=0.0, show=None):
        """Add the root children of a generated BOG under parent: components first (their Link slots left out),
        then every link, the source found by its path. Links to handles outside the file are reported, not made.
        pace > 0: one component at a time, `pace` seconds apart, each folder's links right after its components
        (for a recording: the wire sheet fills block by block); show(path) is called before a folder is filled
        (puts its wire sheet on the screen)."""
        import nbog
        doc = nbog.parse(gen_path)
        parent = '/' + parent.strip('/')
        base = '' if parent == '/' else parent
        by_handle, links = {}, []

        def enc(n, path):
            if n.handle:
                by_handle[n.handle] = path
            o = {'nm': n.kind}
            if n.name is not None:
                o['n'] = nbog.escape_name(n.name)
            for k, v in (('t', n.type), ('v', n.value), ('f', n.flags), ('x', n.facets), ('c', n.cat)):
                if v is not None:
                    o[k] = v
            kids = []
            for c in n.children:
                if c.type == 'baja:Link':
                    links.append((path, {x.name: x.value for x in c.children}))
                else:
                    kids.append(enc(c, path + '/' + nbog.escape_name(c.name)))
            if kids:
                o['s'] = kids
            return o

        tops = [(nbog.escape_name(c.name), enc(c, base + '/' + nbog.escape_name(c.name))) for c in doc.root.children]
        made = ''
        for seg in [x for x in parent.split('/') if x]:      # folders on the way that are not there yet
            if not self.exists(made + '/' + seg):
                self.add(made or '/', seg, {'nm': 'p', 't': 'baja:Folder'})
                log('added folder %s/%s' % (made, seg))
            made += '/' + seg
        ph = self.handle(parent)
        for name, _ in tops:
            if self.exists(base + '/' + name):
                if not replace:
                    raise BoxError('%s/%s is there already (apply --replace swaps it)' % (base, name))
                self.sync({'nm': 'v', 'h': ph, 'n': name})
                log('removed %s/%s' % (base, name))
        if pace > 0:
            return self._apply_paced(doc, base, links, by_handle, pace, show, log)
        for name, b in tops:
            b.pop('n', None)
            self.sync({'nm': 'a', 'h': ph, 'n': name, 'b': b})
            log('added %s/%s  [%s]' % (base, name, b.get('t')))
        ops, hcache = [], {}
        for tpath, f in links:
            src = f.get('sourceOrd') or ''
            spath = _src_path(src, by_handle)
            if not spath:
                log('link not made (source %s is outside the file; nbog.link_ext names one by its slot path): -> %s/%s' % (src, tpath, f.get('targetSlotName')))
                continue
            for q in (spath, tpath):
                if q not in hcache:
                    hcache[q] = self.handle(q)
            s = [{'nm': 'p', 'n': 'sourceOrd', 'v': 'h:' + hcache[spath]}]
            s += [{'nm': 'p', 'n': k, 'v': v} for k, v in f.items() if k != 'sourceOrd' and v not in (None, '')]
            ops.append({'nm': 'a', 'h': hcache[tpath], 'n': 'Link?', 'b': {'nm': 'p', 't': 'baja:Link', 's': s}})
        if ops:
            self.sync(*ops)
        log('%d component(s) at the top, %d link(s)' % (len(tops), len(ops)))

    def _apply_paced(self, doc, base, links, by_handle, pace, show, log):
        """apply, one component at a time (see apply)."""
        import nbog

        def shallow(n):                                  # the component with its properties, without child components
            o = {'nm': n.kind}
            for k, v in (('t', n.type), ('v', n.value), ('f', n.flags), ('x', n.facets), ('c', n.cat)):
                if v is not None:
                    o[k] = v
            kids = []
            for c in n.children:
                if c.type == 'baja:Link' or c.handle:
                    continue
                k = shallow(c)
                k['n'] = nbog.escape_name(c.name)
                kids.append(k)
            if kids:
                o['s'] = kids
            return o

        made, done, ncomp, nlink = set(), set(), [0], [0]

        def make_links(final=False):
            for i, (tpath, f) in enumerate(links):
                if i in done:
                    continue
                src = f.get('sourceOrd') or ''
                spath = _src_path(src, by_handle)
                if not spath:
                    if final:
                        log('link not made (source %s is outside the file; nbog.link_ext names one by its slot path): -> %s/%s' % (src, tpath, f.get('targetSlotName')))
                        done.add(i)
                    continue
                if not final and (spath not in made or tpath not in made):
                    continue
                s = [{'nm': 'p', 'n': 'sourceOrd', 'v': 'h:' + self.handle(spath)}]
                s += [{'nm': 'p', 'n': k, 'v': v} for k, v in f.items() if k != 'sourceOrd' and v not in (None, '')]
                self.sync({'nm': 'a', 'h': self.handle(tpath), 'n': 'Link?', 'b': {'nm': 'p', 't': 'baja:Link', 's': s}})
                done.add(i)
                nlink[0] += 1
                time.sleep(pace / 2.0)

        def put(parent_path, n):
            path = parent_path + '/' + nbog.escape_name(n.name)
            subs = [c for c in n.children if c.handle and c.type != 'baja:Link']
            self.sync({'nm': 'a', 'h': self.handle(parent_path or '/'), 'n': nbog.escape_name(n.name), 'b': shallow(n)})
            made.add(path)
            ncomp[0] += 1
            log('added %s  [%s]' % (path, n.type))
            if subs and (n.type or '').endswith('Folder'):
                if show and any(not (c.type or '').endswith('Folder') for c in subs):   # blocks to watch
                    show(path)
                for c in subs:
                    put(path, c)
                make_links()
            else:
                for c in subs:                           # a component's own children (extensions): no pause
                    put_quiet(path, c)
                time.sleep(pace)

        def put_quiet(parent_path, n):
            path = parent_path + '/' + nbog.escape_name(n.name)
            self.sync({'nm': 'a', 'h': self.handle(parent_path), 'n': nbog.escape_name(n.name), 'b': shallow(n)})
            made.add(path)
            for c in n.children:
                if c.handle and c.type != 'baja:Link':
                    put_quiet(path, c)

        for c in doc.root.children:
            put(base, c)
        make_links(final=True)
        log('%d component(s), %d link(s), one at a time (%.1f s apart)' % (ncomp[0], nlink[0], pace))


def strip(b):
    """A BSON value as the station sent it -> as it is sent back: display texts off."""
    if isinstance(b, dict):
        return {k: strip(v) for k, v in b.items() if k not in ('d', 'dn', 'td', 'l', 'nc', 'stub')}
    if isinstance(b, list):
        return [strip(x) for x in b]
    return b


def simple(typ, value):
    """What a user types -> the simple's string encoding, for the few types where they differ."""
    v = str(value)
    if typ == 'baja:Boolean':
        if v.lower() in ('true', '1', 'on', 'yes', 'active'):
            return 'true'
        if v.lower() in ('false', '0', 'off', 'no', 'inactive'):
            return 'false'
        raise BoxError('not a boolean: %s' % v)
    if typ in ('baja:Double', 'baja:Float'):
        try:
            float(v.replace('inf', 'Infinity') if v in ('+inf', '-inf') else v)
        except ValueError:
            raise BoxError('not a number: %s' % v)
    return v


def patch(b, value):
    """Put a user value into a default BSON value: a simple directly; a status value into its `value`;
    a struct as slot=value,slot=value."""
    if 's' not in b:
        return dict(b, v=simple(b.get('t'), value))
    kids = {c.get('n'): c for c in b['s']}
    ovr = {'control:NumericOverride': 'baja:Double', 'control:BooleanOverride': 'baja:Boolean'}.get(b.get('t'))
    if ovr and 'value' not in kids:           # the station leaves out slots at their default (seen: an empty list)
        kids['value'] = {'nm': 'p', 'n': 'value', 't': ovr}
        b['s'].append(kids['value'])
    if '=' not in str(value) and 'value' in kids:
        pairs = [('value', value)]
    else:
        pairs = [x.split('=', 1) for x in str(value).split(',')]
    for k, v in pairs:
        if k not in kids:
            raise BoxError('the argument (%s) has no slot %s; it has: %s' % (b.get('t'), k, ', '.join(kids)))
        t = kids[k].get('t') or STATUS_VALUE.get(b.get('t')) if k == 'value' else kids[k].get('t')
        kids[k].update(patch(kids[k], v) if 's' in kids[k] else {'v': simple(t, v)})
    return b


def show_tree(b, name, depth, out, indent=0):
    out.append('%s%-*s [%s] h:%s  %s' % ('  ' * indent, max(1, 28 - 2 * indent), name, b.get('t'), b.get('h'), b.get('d', '')))
    if depth <= 0:
        return
    for c in b.get('s', []):
        if c.get('h') and c.get('t') != 'baja:Link' and c.get('n') not in ('proxyExt',):
            show_tree(c, c.get('n'), depth - 1, out, indent + 1)


def show_comp(b, out, contract=()):
    """Slots of one loaded component. The station sends only what differs from the type's defaults: the rest
    comes from the type's contract and is marked (default)."""
    def val(c):
        if 'v' in c and 's' not in c:
            return c['v']
        return c.get('d', '')
    loaded = {c.get('n'): c for c in b.get('s', []) if c.get('nm', 'p') == 'p'}
    seen = set()
    for c in contract:
        if c.get('st') != 'p' or c['n'] in seen:
            continue
        seen.add(c['n'])
        if c['n'] in loaded:
            x = loaded[c['n']]
            out.append('  %-26s %-30s %s%s' % (c['n'], val(x), x.get('t') or (c.get('v') or {}).get('t') or '',
                                               '  (component h:%s)' % x['h'] if x.get('h') else ''))
        else:
            v = c.get('v') or {}
            out.append('  %-26s %-30s %s  (default)' % (c['n'], val(v), v.get('t') or ''))
    for n, c in loaded.items():
        if n in seen:
            continue
        if c.get('t') == 'baja:Link':
            f = {x['n']: x.get('v') for x in c.get('s', [])}
            out.append('  link in   %-22s <- %s.%s   (slot %s)' % (f.get('targetSlotName'), f.get('sourceOrd'), f.get('sourceSlotName'), n))
        else:
            out.append('  %-26s %-30s %s%s  (added slot)' % (n, val(c), c.get('t') or '', '  (component h:%s)' % c['h'] if c.get('h') else ''))
    for k in b.get('nk', []):
        out.append('  link out  %-22s -> %s.%s' % (k.get('ss'), k.get('to'), k.get('ts')))
    acts = [c['n'] for c in contract if c.get('st') == 'a' and 'h' not in c.get('f', '')]
    if acts:
        out.append('  actions: ' + ', '.join(dict.fromkeys(acts)))


ALARM_COLS = ('timestamp, uuid, source, alarmClass, priority, sourceState, ackState, ackRequired, '
              'normalTime, ackTime, user, alarmData.msgText, alarmData.toState')
UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')


def alarms(s, a):
    """alarms list|counts|ack|clear|note|delete: the alarm database (BQL on station:|alarm:) and the BOX channel
    `alarm` (ackAlarms, forceClear, addNoteToAlarms by uuid or source; clearRecords deletes records)."""
    sub, args = a.args[0], a.args[1:]
    if sub in ('list', 'delete'):
        w = []
        if a.open:
            w.append("(ackState = 'unacked' and ackRequired = true or sourceState != 'normal')")
        if a.unacked:
            w.append("ackState = 'unacked' and ackRequired = true")
        if a.active:
            w.append("sourceState != 'normal'")
        if a.cls:
            w.append("alarmClass = '%s'" % a.cls)
        if a.source:
            w.append("source like '%s'" % a.source)
        if a.since:
            w.append("timestamp > '%s'" % a.since)
        cols = ALARM_COLS if sub == 'list' else 'uuid'
        st, _, body = s.ord('station:|alarm:|bql:select %s%s|view:file:ITableToCsv'
                            % (cols, (' where ' + ' and '.join(w)) if w else ''))
        if st != 200:
            raise SystemExit('nweb alarms: alarm query refused (HTTP %s)' % st)
        text = body.decode('utf-8', 'replace').lstrip('\ufeff')
        if sub == 'list':
            sys.stdout.write(text)
            return
        if w:
            args += [r.strip() for r in text.splitlines()[1:] if r.strip()]
    if sub == 'counts':
        sys.stdout.write(s.bql('/Services', 'select slotPath, totalAlarmCount, openAlarmCount, inAlarmCount, '
                                'unackedAlarmCount, timeOfLastAlarm from alarm:AlarmClass').lstrip('\ufeff'))
        return

    def split(items):
        ids = [x for x in items if UUID_RE.match(x)]
        srcs = [x if x.startswith(('local:', 'station:')) else 'local:|station:|slot:' + x
                for x in items if not UUID_RE.match(x)]
        return dict(([('ids', ids)] if ids else []) + ([('srcs', srcs)] if srcs else []))
    box = Box(s)
    try:
        if sub in ('ack', 'clear'):
            r = box.frame([{'c': 'alarm', 'k': {'ack': 'ackAlarms', 'clear': 'forceClear'}[sub], 'b': split(args)}])[0]
            print('%s: %s' % (sub, 'done' if r == [] else json.dumps(r)))
        elif sub == 'note':
            b = split(args[1:])
            b.update(notes=args[0], a=False)
            print(box.frame([{'c': 'alarm', 'k': 'addNoteToAlarms', 'b': b}])[0])
        elif sub == 'delete':
            bad = [x for x in args if not UUID_RE.match(x)]
            if bad or not args:
                raise SystemExit('nweb alarms delete: record uuids, or a filter (--source GLOB ...): %s' % bad)
            print(len(args), 'record(s) deleted:', box.frame([{'c': 'alarm', 'k': 'clearRecords', 'b': {'u': args, 'a': False}}])[0])
        else:
            raise SystemExit('nweb alarms: list | counts | ack | clear | note | delete')
    finally:
        box.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--host', default=os.environ.get('NIA_STATION_HOST'))
    ap.add_argument('--port', default=os.environ.get('NIA_WEB_PORT', '443'))
    ap.add_argument('--user', default=os.environ.get('NIA_STATION_USER', 'admin'))
    ap.add_argument('--password-env')
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--depth', type=int, default=1)
    ap.add_argument('--seconds', type=float, default=60)
    ap.add_argument('--every', type=float, default=5)
    ap.add_argument('--hold', type=float, default=10)
    ap.add_argument('--timeout', type=float, default=300)
    ap.add_argument('--type', dest='typ')
    ap.add_argument('--replace', action='store_true')
    ap.add_argument('--open', action='store_true')
    ap.add_argument('--unacked', action='store_true')
    ap.add_argument('--active', action='store_true')
    ap.add_argument('--class', dest='cls')
    ap.add_argument('--source')
    ap.add_argument('--since')
    ap.add_argument('--pace', type=float, default=0.0)
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--zoom', type=int, default=2)
    ap.add_argument('cmd', choices=['login', 'get', 'ord', 'bql', 'points', 'watch', 'wait', 'audit', 'tree', 'read', 'type', 'invoke', 'set',
                                    'add', 'link', 'unlink', 'remove', 'rename', 'apply', 'pxview', 'save', 'box', 'alarms', 'program',
                                    'change', 'commission'])
    ap.add_argument('args', nargs='*')
    # change / commission take their own options (nchange.py, ncommission.py): everything after the verb is theirs
    argv, rest, i = sys.argv[1:], None, 0
    with_value = {'--host', '--port', '--user', '--password-env', '--depth', '--seconds', '--every', '--hold',
                  '--timeout', '--type', '--class', '--source', '--since', '--pace', '--zoom'}
    while i < len(argv):
        if argv[i] in with_value:
            i += 2
            continue
        if not argv[i].startswith('-'):
            if argv[i] in ('change', 'commission'):
                argv, rest = argv[:i + 1], argv[i + 1:]
            break
        i += 1
    a = ap.parse_args(argv)
    sub = None
    if a.cmd == 'change':
        import nchange
        online, sub = nchange.needs_station(rest)
        if not online:
            return nchange.main(None, None, None, sub)
    elif a.cmd == 'commission':
        import ncommission
        sub = ncommission.parser().parse_args(rest)
    need = {'get': 1, 'ord': 1, 'bql': 2, 'watch': 2, 'wait': 3, 'read': 1, 'type': 1, 'invoke': 2, 'set': 2, 'add': 3, 'link': 2,
            'unlink': 1, 'remove': 1, 'rename': 2, 'apply': 2, 'pxview': 3, 'box': 2, 'alarms': 1, 'program': 2}.get(a.cmd, 0)
    if len(a.args) < need:
        raise SystemExit('nweb %s: %d argument(s) needed; see nweb.py --help' % (a.cmd, need))
    if not a.host:
        raise SystemExit('nweb: no station host (--host or NIA_STATION_HOST)')
    if a.password_env:
        pw = os.environ.get(a.password_env)
        if not pw:
            raise SystemExit('nweb: environment variable %s is empty' % a.password_env)
    else:
        pw = sys.stdin.readline().rstrip('\r\n')
    s = Station(a.host, a.port, a.verify)
    st, url, body = s.login(a.user, pw)
    if a.cmd == 'change':
        return nchange.main(s, a.host, a.user, sub)
    if a.cmd == 'commission':
        return ncommission.main(s, a.host, a.user, sub)
    if a.cmd == 'login':
        print('logged in as %s; landing page %s (HTTP %s, %d bytes)' % (a.user, url, st, len(body)))
    elif a.cmd == 'get':
        st, url, body = s.request(a.args[0])
        sys.stderr.write('HTTP %s %s\n' % (st, url))
        sys.stdout.write(body.decode('utf-8', 'replace'))
    elif a.cmd == 'ord':
        st, url, body = s.ord(a.args[0])
        sys.stderr.write('HTTP %s %s\n' % (st, url))
        sys.stdout.write(body.decode('utf-8', 'replace'))
    elif a.cmd == 'bql':
        sys.stdout.write(s.bql(a.args[0], a.args[1]))
    elif a.cmd == 'points':
        base = a.args[0] if a.args else '/'
        rows = list(csv.reader(io.StringIO(s.bql(base, 'select slotPath, out, type from baja:Component where out != null'))))
        for r in rows[1:]:
            if r:
                print('%-44s %-28s %s' % (r[0].replace('slot:', ''), r[1], r[2] if len(r) > 2 else ''))
    elif a.cmd == 'alarms':
        alarms(s, a)
    elif a.cmd == 'audit':
        n = int(a.args[0]) if a.args else 30
        st, url, body = s.ord('station:|history:^AuditHistory|bql:select timestamp, operation, target, slotName, '
                              'value, userName|view:file:ITableToCsv')
        if st != 200:
            raise SystemExit('nweb audit: HTTP %s (no AuditHistoryService in this station?)' % st)
        lines = body.decode('utf-8', 'replace').lstrip('\ufeff').splitlines()
        print('\n'.join(lines[:1] + lines[1:][-n:]))
    elif a.cmd == 'watch':
        base = '/' + a.args[0].strip('/')
        names = [x for x in a.args[1].split(',') if x]
        print('time     ' + ' '.join('%12s' % n.split('/')[-1][:12] for n in names))
        end = time.time() + a.seconds
        while True:
            v = values(s, base)
            print(time.strftime('%H:%M:%S ') + ' '.join('%12s' % pick(v, base, n) for n in names), flush=True)
            if time.time() + a.every > end:
                break
            time.sleep(a.every)
    elif a.cmd == 'wait':
        path = '/' + a.args[0].strip('/')
        base, name = path.rsplit('/', 1)
        lo, hi = a.args[1], a.args[2]
        end, since = time.time() + a.timeout, None
        while True:
            x = pick(values(s, base or '/'), base or '/', name)
            try:
                ok = float(lo) <= float(x) <= float(hi)
            except ValueError:
                ok = x.lower() in (lo.lower(), hi.lower())
            now = time.time()
            since = (since or now) if ok else None
            print('%s %s = %s%s' % (time.strftime('%H:%M:%S'), name, x, '  in range %.0f s' % (now - since) if ok else ''), flush=True)
            if ok and now - since >= a.hold:
                break
            if now > end:
                raise SystemExit('nweb wait: %s not within %s..%s for %s s after %s s (last %s)' % (path, lo, hi, a.hold, a.timeout, x))
            time.sleep(min(a.every, 2))
    else:
        box = Box(s)
        try:
            out = []
            if a.cmd == 'tree':
                path = a.args[0] if a.args else '/'
                show_tree(box.load(path, max(0, a.depth - 1)), path, a.depth, out)
            elif a.cmd == 'read':
                b = box.load(a.args[0])
                out.append('%s [%s] h:%s  %s' % (a.args[0], b.get('t'), b.get('h'), b.get('d', '')))
                show_comp(b, out, box.contract(b.get('t')) if b.get('t') else ())
            elif a.cmd == 'type':
                for t in a.args:
                    out.append('%s  (%s)' % (t, ' < '.join([t] + [x for x in _parents(box, t)])))
                    for c in box.contract(t):
                        if 'n' not in c:       # an enum answers with its tags (t = tag, o = ordinal), not slots
                            out.append('  %-9s %-26s ordinal %s' % ('tag', c.get('t', c.get('d', '?')), c.get('o', '?')))
                            continue
                        v = c.get('v') or {}
                        kind = {'p': 'property', 'a': 'action', 't': 'topic'}.get(c.get('st'), c.get('st'))
                        out.append('  %-9s %-26s %-28s flags %-6s default %-18s from %s' % (
                            kind, c['n'], v.get('t') or '', c.get('f', '-'), v.get('v', v.get('d', '')) if v else '', c['from']))
            elif a.cmd == 'invoke':
                r = box.invoke(a.args[0], a.args[1], a.args[2] if len(a.args) > 2 else None)
                out.append('invoked %s on %s%s' % (a.args[1], a.args[0], '' if r is None else ': ' + json.dumps(strip(r))))
            elif a.cmd == 'set':
                out.append('set %s = %s  (%s)' % (a.args[0], a.args[1], box.set(a.args[0], a.args[1], a.typ)))
            elif a.cmd == 'add':
                parent, name, typ = a.args[:3]
                nn = box.add(parent, name, {'nm': 'p', 't': typ})
                p = parent.rstrip('/') + '/' + nn
                out.append('added %s [%s]' % (p, typ))
                for kv in a.args[3:]:
                    k, v = kv.split('=', 1)
                    out.append('set %s/%s = %s  (%s)' % (p, k, v, box.set(p + '/' + k, v)))
            elif a.cmd == 'link':
                out.append('linked %s -> %s (slot %s)' % (a.args[0], a.args[1], box.link(a.args[0], a.args[1])))
            elif a.cmd == 'unlink':
                dp, names = box.links_into(a.args[0])
                for nm in names:
                    box.remove(dp.rstrip('/') + '/' + nm)
                out.append('%d link(s) into %s removed' % (len(names), a.args[0]))
            elif a.cmd == 'remove':
                box.remove(a.args[0])
                out.append('removed %s' % a.args[0])
            elif a.cmd == 'rename':
                box.rename(a.args[0], a.args[1])
                out.append('renamed %s to %s' % (a.args[0], a.args[1]))
            elif a.cmd == 'program':
                import nprog
                comp = box.load(a.args[1])
                if comp.get('t') != 'program:Program':
                    raise BoxError('%s is a %s, not a program:Program' % (a.args[1], comp.get('t')))
                slots = [x for x in comp.get('s', []) if x.get('n') != 'code' and x.get('nm') == 'p']
                if a.args[0] == 'show':
                    for x in slots:
                        out.append('%-16s %-24s f=%s' % (x.get('n'), x.get('t'), x.get('f', '')))
                    code = next((x for x in comp.get('s', []) if x.get('n') == 'code'), {})
                    for c in code.get('s', []):
                        if c.get('n') != 'classFile':
                            out.append('code/%-12s %s' % (c.get('n'), (c.get('v') or '')[:400]))
                elif a.args[0] == 'set' and len(a.args) > 2:
                    if nprog.missing_jars():
                        raise BoxError('jars missing in %s: %s' % (nprog.JARS, nprog.missing_jars()))
                    name, size, cs, b = nprog.code_bson(open(a.args[2], encoding='utf-8').read(), slots)
                    box.sync({'nm': 's', 'h': box.handle(a.args[1]), 'n': 'code', 'b': b})
                    out.append('%s: code set (%s, %d bytes of class, checksum %d): reloaded' % (a.args[1], name, size, cs))
                else:
                    raise BoxError('nweb program show PATH | set PATH SOURCE.java')
            elif a.cmd == 'apply':
                show = None
                if a.show:
                    nia = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nia.sh')

                    def show(path):
                        import subprocess
                        subprocess.run([nia, 'show', path], stdout=subprocess.DEVNULL, check=False)
                        if a.zoom > 0:
                            subprocess.run([nia, 'zoom', 'out', str(a.zoom)], stdout=subprocess.DEVNULL, check=False)
                        print('on the screen: %s' % path, flush=True)
                try:
                    box.apply(a.args[0], a.args[1], a.replace,
                              (lambda m: print(m, flush=True)) if a.pace > 0 else out.append, a.pace, show)
                except (TimeoutError, socket.timeout, urllib.error.URLError) as e:
                    # seen once (4.15u5): the station hung inside an apply and kept the new components without
                    # links and not started. The state is unknown: never go on as if the apply had worked
                    print('\n'.join(out))
                    raise SystemExit('nweb apply: NO ANSWER from the station in the middle of the apply (%s). The '
                                     'station may hold components without links that are not started. Read a '
                                     'generated value back (an out equal to its fallback, a link) before anything '
                                     'else; if removes and reads time out too: station.sh plat "stopstation -kill '
                                     '<name>", start it, apply again (reference/findings.md). Over a slow link: '
                                     'raise NIA_HTTP_TIMEOUT and apply again with --replace.' % e)
            elif a.cmd == 'pxview':
                path, name, ordv = a.args[:3]
                base = path.rstrip('/')
                if box.exists(base + '/' + name):
                    # replace an older view of that name, never anything else: a view named like a child folder
                    # removed the folder with all its links (seen: view "Peak" over the folder Peak)
                    t = box.load(base + '/' + name).get('t')
                    if t != 'baja:PxView':
                        raise BoxError('%s/%s exists and is a %s, not a view: choose another view name'
                                       % (base, name, t))
                    box.remove(base + '/' + name)
                box.add(path, name, {'nm': 'p', 't': 'baja:PxView',
                                     's': [{'nm': 'p', 'n': 'pxFile', 't': 'baja:Ord', 'v': ordv}]})
                out.append('%s has the view %s -> %s   (ord: station:|slot:%s|view:%s)' % (path, name, ordv, base or '/', name))
            elif a.cmd == 'save':
                box.invoke('/', 'save')
                out.append('station saved')
            elif a.cmd == 'box':
                r = box.frame([{'c': a.args[0], 'k': a.args[1], 'b': json.loads(a.args[2]) if len(a.args) > 2 else {}}])[0]
                out.append(json.dumps(r, indent=1))
            print('\n'.join(out))
        except BoxError as e:
            print('\n'.join(out))
            raise SystemExit('nweb %s: %s' % (a.cmd, e))
        finally:
            box.close()


def values(station, base):
    """{slot path: out.value} of every component with an out under base."""
    rows = csv.reader(io.StringIO(station.bql(base, 'select slotPath, out.value from baja:Component where out != null')))
    return {r[0].replace('slot:', ''): r[1] for r in list(rows)[1:] if len(r) > 1}


def pick(vals, base, name):
    base = '' if base == '/' else base
    if base + '/' + name.strip('/') in vals:
        return vals[base + '/' + name.strip('/')]
    hit = [v for k, v in vals.items() if k.rsplit('/', 1)[-1] == name]
    return hit[0] if len(hit) == 1 else ('?' if not hit else 'ambiguous')


def _parents(box, t):
    box.contract(t)
    out, p = [], box.types.get(t, {}).get('p')
    while p and p not in out:
        out.append(p)
        p = box.types.get(p, {}).get('p')
    return out


if __name__ == '__main__':
    main()
