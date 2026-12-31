#!/usr/bin/env python3
"""nprog.py - Niagara 4 Program objects (program:Program: Java inside a component) without Workbench.
Proven on 4.15 (2026-12-09). Does what Workbench's Program editor does on "Save and compile", from text:
  1. wraps the source (the methods, as the editor shows them) the way the editor does: imports, a getter and a
     setter per dynamic property, all in `public class Prog_<32 hex> extends com.tridium.program.ProgramBase`;
  2. compiles it with a Java 8 javac (or newer, `--release 8`) against the station's baja.jar, nre.jar and
     program-rt.jar (fetch them once from the Workbench machine: bin/ext/baja.jar, bin/ext/nre.jar,
     modules/program-rt.jar; directory NIA_PROGRAM_JARS, default ~/.niagara/program-jars);
  3. gives a program:Program with code = program:ProgramCode {className, classFile (base64), dependencies,
     checksum (as Workbench computes it: its editor then shows "up-to-date"), source} plus the dynamic slots.
No signature: the station runs unsigned programs (log "Program not signed") unless system.properties sets
program.requireSigning=true. One class only: no inner or anonymous classes, no lambdas.

In a generator:
  import nprog
  calc = f.add(nprog.program('Calc', SRC, [['inA', 'baja:StatusNumeric', 'xs', 0.0],
                                           ['out', 'baja:StatusNumeric', 'rs', 0.0]], at=(16, 2, 10)))
CLI:
  nprog.py build SPEC.json -o OUT.bog      SPEC: {"folder": "F", "programs": [{"name", "source", "props", "at", "imports"}]}
On a running station (through nweb.py, password as for nweb):
  nweb.py program show PATH                the Program's slots and code (no classFile)
  nweb.py program set PATH SOURCE.java     compile against its live slots, set the whole `code`: reloads at once
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nbog  # noqa: E402

JARS = os.environ.get('NIA_PROGRAM_JARS', os.path.expanduser('~/.niagara/program-jars'))

DEFAULT_IMPORTS = [('java', 'java.util'), ('nre', 'javax.baja.nre.util'), ('baja', 'javax.baja.sys'),
                   ('baja', 'javax.baja.status'), ('baja', 'javax.baja.util'), ('program-rt', 'com.tridium.program')]

PRIM = {  # baja type -> (java type, ProgramBase getter/setter suffix)
    'baja:Boolean': ('boolean', 'Boolean'), 'baja:Integer': ('int', 'Int'), 'baja:Float': ('float', 'Float'),
    'baja:String': ('String', 'String'), 'baja:Double': ('double', 'Double'), 'baja:Long': ('long', 'Long')}


def jhash(s):
    """java.lang.String.hashCode as a signed 32-bit int."""
    h = 0
    for ch in s.encode('utf-16-be').decode('utf-16-be'):
        for unit in ([ord(ch)] if ord(ch) < 0x10000 else
                     [0xD800 + ((ord(ch) - 0x10000) >> 10), 0xDC00 + ((ord(ch) - 0x10000) & 0x3FF)]):
            h = (31 * h + unit) & 0xFFFFFFFF
    return h - (1 << 32) if h >= (1 << 31) else h


def checksum(source, props):
    """BProgramEditor.computeChecksum: source.hashCode() ^ name.hashCode() ^ typeName.hashCode() over every
    non-frozen (dynamic) property of the Program, wsAnnotation included when it is there."""
    c = jhash(source) & 0xFFFFFFFF
    for name, typ in props:
        c ^= jhash(name) & 0xFFFFFFFF
        c ^= jhash(typ.split(':', 1)[1]) & 0xFFFFFFFF
    return c - (1 << 32) if c >= (1 << 31) else c


def cap(s):
    return s[:1].upper() + s[1:]


def wrapper(class_name, source, props, imports):
    out = ['/* Auto-generated ProgramImpl Code */', '']
    for _mod, pkg in imports:
        out.append('import %s.*;' % pkg)
    out += ['', 'public class %s' % class_name, '  extends com.tridium.program.ProgramBase', '{', '']
    for name, typ, *_ in props:
        if typ in PRIM:
            jt, suf = PRIM[typ]
            out.append('  public %s get%s() { return get%s("%s"); }' % (jt, cap(name), suf, name))
            out.append('  public void set%s(%s v) { set%s("%s", v); }' % (cap(name), jt, suf, name))
        else:
            jt = 'B' + typ.split(':', 1)[1]
            out.append('  public %s get%s() { return (%s)get("%s"); }' % (jt, cap(name), jt, name))
            out.append('  public void set%s(%s v) { set("%s", v); }' % (cap(name), jt, name))
    out += ['', source, '}', '']
    return '\n'.join(out)


def compile_class(class_name, java_text, jars):
    cp = os.pathsep.join(os.path.join(jars, j) for j in ('baja.jar', 'nre.jar', 'program-rt.jar'))
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, class_name + '.java')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(java_text)
        r = subprocess.run(['javac', '-encoding', 'UTF-8', '-source', '8', '-target', '8', '-nowarn',
                            '-classpath', cp, '-d', d, src], capture_output=True, text=True)
        if r.returncode:
            sys.stderr.write(java_text + '\n' + r.stdout + r.stderr)
            raise SystemExit('nprog: javac failed for %s' % class_name)
        files = sorted(x for x in os.listdir(d) if x.endswith('.class'))
        if files != [class_name + '.class']:
            raise SystemExit('nprog: inner classes (%s) need extra #sig-less blob slots: not supported' % files)
        return open(os.path.join(d, files[0]), 'rb').read()


def status_node(name, typ, flags, value):
    kind = {'baja:StatusNumeric': 'numeric', 'baja:StatusBoolean': 'boolean',
            'baja:StatusEnum': 'enum', 'baja:StatusString': 'string'}.get(typ)
    if kind:
        n = nbog.status_value(kind, value if value is not None else (False if kind == 'boolean' else 0.0))
        n.name, n.flags = name, flags or None
        return n
    v = value
    if isinstance(v, bool):
        v = 'true' if v else 'false'
    elif isinstance(v, float):
        v = nbog.jdouble(v)
    return nbog.Node(name, typ, None if v is None else str(v), flags or None)


def program(name, source, props, jars=JARS, at=None, imports=(), class_name=None):
    """An nbog Node of type program:Program, compiled. props: [name, type, flags, value]."""
    names = [q[0] for q in props]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:                           # javac would say "method getX() is already defined" deep in the wrapper
        raise ValueError('nprog: slot name used twice in %s: %s' % (name, ', '.join(dup)))
    class_name = class_name or 'Prog_' + uuid.uuid4().hex
    imps = DEFAULT_IMPORTS + [tuple(i.split(':', 1)) for i in imports]
    cls = compile_class(class_name, wrapper(class_name, source, props, imps), jars)
    p = nbog.comp(name, 'program:Program')
    code = p.add(nbog.Node('code', 'program:ProgramCode'))
    code.add(nbog.Node('className', value=class_name))
    code.add(nbog.Node('classFile', 'baja:Blob', base64.b64encode(cls).decode()))
    deps = ['program-rt', 'nre', 'baja'] + [m for m, _ in imps if m not in ('java', 'nre', 'baja', 'program-rt')]
    code.add(nbog.Node('dependencies', value=';'.join(dict.fromkeys(deps))))
    plist = [(n, t) for n, t, *_ in props] + ([('wsAnnotation', 'baja:WsAnnotation')] if at else [])
    code.add(nbog.Node('checksum', value=str(checksum(source, plist))))
    code.add(nbog.Node('source', value=source))
    if imports:
        code.add(nbog.Node('userDefinedImports', value=';'.join(imports)))
    for n, t, flags, *v in props:
        p.add(status_node(n, t, flags, v[0] if v else None))
    if at:
        p.at(*at)
    return p


def missing_jars(jars=JARS):
    return [j for j in ('baja.jar', 'nre.jar', 'program-rt.jar') if not os.path.isfile(os.path.join(jars, j))]


def code_bson(source, slots, jars=JARS, imports=()):
    """The whole `code` struct for a Program whose dynamic slots are `slots` (BOX loads: dicts with n, t, f)."""
    props = [[s['n'], s['t'], s.get('f', '')] for s in slots
             if s.get('t') not in ('baja:Link', 'baja:ConversionLink', 'baja:WsAnnotation', 'program:ProgramAction', None)]
    cls_name = 'Prog_' + uuid.uuid4().hex
    imps = DEFAULT_IMPORTS + [tuple(i.split(':', 1)) for i in imports]
    cls = compile_class(cls_name, wrapper(cls_name, source, props, imps), jars)
    deps = ['program-rt', 'nre', 'baja'] + [m for m, _ in imps if m not in ('java', 'nre', 'baja', 'program-rt')]
    cs = checksum(source, [(s['n'], s['t']) for s in slots if s.get('t')])     # links and wsAnnotation included
    return cls_name, len(cls), cs, {'nm': 'p', 't': 'program:ProgramCode', 's': [
        {'nm': 'p', 'n': 'className', 'v': cls_name},
        {'nm': 'p', 'n': 'classFile', 'v': base64.b64encode(cls).decode()},
        {'nm': 'p', 'n': 'dependencies', 'v': ';'.join(dict.fromkeys(deps))},
        {'nm': 'p', 'n': 'checksum', 'v': str(cs)},
        {'nm': 'p', 'n': 'source', 'v': source}]
        + ([{'nm': 'p', 'n': 'userDefinedImports', 'v': ';'.join(imports)}] if imports else [])}


def main(argv):
    if len(argv) < 2 or argv[0] != 'build':
        print(__doc__)
        return 2
    spec = json.load(open(argv[1]))
    out = argv[argv.index('-o') + 1] if '-o' in argv else 'prog.bog'
    jars = argv[argv.index('--jars') + 1] if '--jars' in argv else JARS
    doc = nbog.new_doc()
    parent = doc.root.add(nbog.Folder(spec['folder'])) if spec.get('folder') else doc.root
    for pr in spec['programs']:
        parent.add(program(pr['name'], pr['source'], pr['props'], jars, pr.get('at'), pr.get('imports', ())))
    nbog.write(doc, out)
    print(out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
