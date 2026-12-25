#!/usr/bin/env python3
"""make_popup.py - the ONE shared tuning pop-up: px/PidTune.px (station: px/pidtune/PidTune.px), the view `Tuning` of every tuner folder Tune_<tag>.
Every ord is relative to that folder (slot:Tuner, slot:Cmd, slot:Err, slot:U), so one file serves every loop; a
plant page opens it with popup(.., 'station:|slot:<path>/Tune_<tag>|view:Tuning').

Layout: one wide window; left the values (PV, set value, output,
mode, Kp / Ti / Td with -/+ buttons, limits, last tuning), below them the tuner (Start, Abort / close, the step row
with its transition condition and step time, cycle n of 3, a progress bar, Ku / Tu / a / d, the rule, present and
proposed values side by side with the change in %, Apply, Undo, the reason of an abort). Ku / Tu / a are this test's
only in Result; otherwise the last valid result, marked "last result <time> (not this run)", and no proposal.; right the trend of the
test over the full height: PV minus set value above, output below (points Err and U, history every 1 s).
Buttons set the folder's command point Cmd (1 start, 2 abort / close, 3 apply, 4 undo, 11..13 rule, 21..26 edits);
the tuner reads it and sets it back to 0.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (('..', '..', 'scripts'), ('..', '..', 'skill', 'scripts')):   # the skill's scripts: public layout, or beside skill/
    if os.path.isdir(os.path.join(HERE, *_d)):
        sys.path.insert(0, os.path.join(HERE, *_d)); break
import npx  # noqa: E402

INK, GREY, PV, SPC, OUTC, TEAL, RED = '#1f2328', '#6b7178', '#2b63d9', '#2e9a4e', '#d9921f', '#0f7f86', '#c8352b'
HEAD = '#253341'
W, H = 1240, 740
p = npx.Page(W, H, background='#eef0f2', fit=True)
T = 'slot:Tuner'
CMD = 'slot:Cmd/set'


def val(x, y, w, h, slot, size=14, fg=INK, bold=True, halign='left', unit=False):
    fmt = '%' + slot + ('%' if slot in ('ltext', 'unit') else '.value%')
    p.value(x, y, T, fmt=fmt, w=w, h=h, size=size, fg=fg, bg=None, bold=bold, halign=halign)


def btn(x, y, w, text, arg, h=30):
    p.button(x, y, w, text, CMD, str(arg), h=h)


# ---- header
p.rect(0, 0, W, 54, fill=HEAD, stroke=HEAD)
p.value(20, 10, T, fmt='TIC %tag%', w=150, h=34, size=20, fg='white', bg=None, halign='left')
p.value(180, 15, T, fmt='%ltext%', w=520, h=26, size=13, bold=False, fg='white', bg=None, halign='left')
p.value(960, 13, T, fmt='%mode.value%', w=264, h=28, size=13, fg='white', bg=None, halign='left')   # left: a right-aligned
                                                                    # bold value lost its last letter ("Manua")
p.state(720, 13, 160, 'slot:Tuner/marker', 'TUNE running', '', true_fg='#ffcf4a', false_fg='#ffffff', h=28, size=13)

# ---- left: the loop's values
L = 20
for i, (name, slot, col) in enumerate((('PV', 'pv', PV), ('Set value', 'sp', SPC), ('Output', 'u', OUTC))):
    x = L + 196 * i
    p.card(x, 66, 186, 76, None)
    p.label(x + 10, 70, 120, 18, name, size=10, bold=True, fg=GREY)
    val(x + 10, 92, 120, 40, slot, size=24, fg=col, halign='right')
    if slot == 'u':
        p.label(x + 130, 104, 50, 22, '%', size=12, fg=GREY)
    else:
        val(x + 130, 104, 56, 22, 'unit', size=12, fg=GREY, bold=False)
p.label(L, 150, 60, 22, 'Mode', size=11, fg=GREY)
val(L + 60, 150, 170, 22, 'mode', size=12)
p.label(L + 260, 150, 80, 22, 'Direction', size=11, fg=GREY)
val(L + 340, 150, 230, 22, 'dirText', size=11, bold=False)
rows = (('Gain Kp  (% per unit)', 'kp', 21, 22, '-0.1', '+0.1'), ('Integral Ti  s', 'ti', 23, 24, '-10', '+10'),
        ('Derivative Td  s', 'td', 25, 26, '-10', '+10'))
for i, (name, slot, dn, up, td, tu) in enumerate(rows):
    y = 180 + 36 * i
    p.rect(L, y, 566, 32, fill='#f6f7f8', stroke='#f6f7f8')
    p.label(L + 10, y + 5, 190, 22, name, size=11)
    btn(L + 300, y + 2, 56, td, dn, h=28)
    val(L + 362, y + 4, 96, 24, slot, size=15, halign='right')
    btn(L + 466, y + 2, 56, tu, up, h=28)
p.label(L, 290, 100, 20, 'Output limits', size=10, fg=GREY)
val(L + 100, 290, 130, 20, 'limText', size=10, bold=False)
p.label(L + 260, 290, 90, 20, 'Last tuning', size=10, fg=GREY)
val(L + 350, 290, 216, 20, 'tLast', size=10, bold=False)
p.line(L, 316, L + 566, 316, stroke='#c9cdd1', pen=1)

# ---- left: the tuner
btn(L, 326, 130, 'Start test', 1, h=34)
btn(L + 138, 326, 150, 'Abort / close', 2, h=34)
val(L + 300, 326, 266, 34, 'ask', size=9, bold=False, fg=GREY)
p.card(L, 368, 566, 62, None)
val(L + 10, 372, 200, 24, 'stepLine', size=14)
val(L + 220, 372, 200, 24, 'cycleText', size=12, bold=False)
val(L + 430, 372, 126, 24, 'stepTime', size=14, halign='right')
p.value(L + 10, 400, T, fmt='next: %condText.value%', w=546, h=22, size=10, bold=False, fg=GREY, bg=None, halign='left')
p.bar(L, 436, 566, 10, 'slot:Tuner/progress', 0, 100, fill=TEAL)
val(L, 452, 566, 22, 'reasonText', size=11, fg=RED)
for i, (name, slot, unit) in enumerate((('Ku', 'sKu', ''), ('Tu', 'sTu', 's'), ('a', 'sAmp', '%'), ('relay d', 'sDz', '%'))):
    x = L + 142 * i
    p.label(x, 478, 80, 18, name, size=10, bold=True, fg=GREY)
    val(x, 496, 96, 26, slot, size=16)
    if unit:
        p.label(x + 100, 500, 30, 20, unit, size=10, fg=GREY)
p.label(L, 534, 50, 26, 'Rule', size=11, fg=GREY)
btn(L + 50, 532, 160, 'Calm PI', 11)
btn(L + 218, 532, 160, 'Fast PI', 12)
btn(L + 386, 532, 120, 'PID', 13)
val(L + 50, 566, 180, 20, 'ruleText', size=10, bold=False, fg=TEAL)
val(L + 236, 566, 330, 20, 'resHead', size=10, bold=True, fg=GREY)   # whose result the numbers are (left-aligned: a
                                                                    # right-aligned bold label lost its last letters)
p.label(L + 150, 590, 80, 18, 'present', size=10, bold=True, fg=GREY, halign='right')
p.label(L + 250, 590, 80, 18, 'proposed', size=10, bold=True, fg=GREY, halign='right')
p.label(L + 340, 590, 70, 18, 'change %', size=10, bold=True, fg=GREY, halign='right')
for i, (name, now, prop, ch) in enumerate((('Kp', 'kp', 'sPKp', 'sChKp'), ('Ti  s', 'ti', 'sPTi', 'sChTi'),
                                           ('Td  s', 'td', 'sPTd', 'sChTd'))):
    y = 610 + 30 * i
    p.rect(L, y, 420, 28, fill='#f6f7f8', stroke='#f6f7f8')
    p.label(L + 10, y + 4, 80, 20, name, size=11)
    val(L + 150, y + 4, 80, 20, now, size=12, bold=False, halign='right')
    val(L + 250, y + 4, 80, 20, prop, size=12, fg=TEAL, halign='right')
    val(L + 340, y + 4, 70, 20, ch, size=12, bold=False, halign='right')
btn(L + 436, 610, 130, 'Apply', 3, h=40)
btn(L + 436, 658, 130, 'Undo', 4, h=30)
p.state(L + 436, 692, 130, 'slot:Tuner/clamp', 'clamped to limits', '', true_fg=RED, false_fg=GREY, h=18, size=9)

# ---- right: the trend of the test
R = 610
p.card(R, 66, W - R - 16, H - 82, None)
p.label(R + 12, 72, 300, 20, 'TREND OF THE TEST', size=10, bold=True, fg=GREY)
p.label(R + 12, 94, 560, 18, 'PV minus set value (Err, % of span)', size=10, fg=PV)
p.chart(R + 12, 114, W - R - 40, 290, 'slot:Err')
p.label(R + 12, 412, 560, 18, 'Output (U, %)', size=10, fg=OUTC)
p.chart(R + 12, 432, W - R - 40, 280, 'slot:U')

out = os.path.join(HERE, 'px', 'PidTune.px')
os.makedirs(os.path.dirname(out), exist_ok=True)   # px/ is not shipped: the station copy is station/px/pidtune/
p.write(out)
print('wrote', out)
print('\n'.join(p.positions()))
