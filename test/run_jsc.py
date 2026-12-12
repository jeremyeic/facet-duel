#!/usr/bin/env python3
"""Run the engine tests without Node: pull the ENGINE, CLASSIC and PROTO sections out of the single source file
and run each test file with macOS jsc. The Node test files' loader lines (everything up to `const {E, P} = ctx;`)
are replaced by the sections themselves, and a tiny `process`/`console` shim stands in for Node.
Usage: python3 test/run_jsc.py [engine.test.js classic.test.js ...]   (default: both)"""
import os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.environ.get('SRC') or os.path.join(ROOT, 'src', 'facet.src.html')
src = open(SRC, encoding='utf-8').read()

def section(n):
    m = re.search(r'/\*@@%s-BEGIN@@\*/(.*?)/\*@@%s-END@@\*/' % (n, n), src, re.S)
    return m.group(1) if m else ''

JSC = '/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc'
PRELUDE = r'''
var self = this;
var crypto = {getRandomValues: function(a){ for (var i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256); return a; }};
var __exit = 0;
var process = {env: {}, exit: function(c){ __exit = c || 0; throw {__exit: true}; }};
if (typeof console === 'undefined') var console = {log: function(){ print(Array.prototype.join.call(arguments, ' ')); }};
'''
files = sys.argv[1:] or ['engine.test.js', 'classic.test.js']
bad = 0
for f in files:
    path = os.path.join(HERE, f)
    if not os.path.exists(path):
        print('skip (missing)', f); continue
    body = open(path, encoding='utf-8').read()
    cut = body.find('const {E, P} = ctx;')
    if cut >= 0: body = body[cut + len('const {E, P} = ctx;'):]
    code = PRELUDE + section('ENGINE') + section('CLASSIC') + section('PROTO') + '\ntry {\n' + body + '\n} catch (e) { if (!(e && e.__exit)) { print("ERROR " + e + "\\n" + (e && e.stack)); __exit = 1; } }\nprint("__EXIT " + __exit);\n'
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as t:
        t.write(code)
    r = subprocess.run([JSC, t.name], capture_output=True, text=True)
    out = r.stdout + r.stderr
    code_line = [l for l in out.splitlines() if l.startswith('__EXIT ')]
    rc = int(code_line[-1].split()[1]) if code_line else 1
    print('=== %s: %s' % (f, 'PASS' if rc == 0 and r.returncode == 0 else 'FAIL'))
    print('\n'.join(l for l in out.splitlines() if not l.startswith('__EXIT '))[-4000:])
    if rc or r.returncode: bad += 1
sys.exit(1 if bad else 0)
