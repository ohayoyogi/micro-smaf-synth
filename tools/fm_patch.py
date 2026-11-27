# SPDX-License-Identifier: MIT
"""The two constructors that every voice definition uses: one operator and one patch."""


def op(w=0, m=1, tl=0, ar=15, dr=0, sr=0, rr=8, sl=0, ksl=0, ksr=0, am=0, dt=0):
    return dict(wave=w, multi=m, tl=tl, ar=ar, dr=dr, sr=sr, rr=rr, sl=sl, ksl=ksl, ksr=ksr, am=am, dt=dt)


def patch(alg, ops, fb=0, fb2=0, lfo=0):
    return dict(n_ops=len(ops), alg=alg, fb=fb, fb2=fb2, lfo=lfo, trim=0, ops=ops)
