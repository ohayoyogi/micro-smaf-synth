#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measures the Classic drum kit and checks it against the design in tools/drum_spec.py.

usage: audit_drums.py [PROFILE.mspf | --drums DIR] [--table]

Without arguments the tool checks profiles/classic.mspf. With --drums DIR it checks the drum_pcm_*.inc files that tools/pack_drum_pcm.py wrote to DIR, and with
a profile file the drums of that profile. It renders one hit of every key through build/mss2wav and prints the
keys and the relations of the kit that miss their ranges. The exit status is 1 when something fails.

  --table   print the measurements of every key as well
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drum_spec  # noqa: E402
import measure_drums  # noqa: E402


def main():
    args = sys.argv[1:]
    table = "--table" in args
    args = [a for a in args if a != "--table"]
    with tempfile.TemporaryDirectory() as tmp:
        if not args:
            profile = os.path.join(HERE, "..", "profiles", "classic.mspf")
        elif not args[0].startswith("--"):
            profile = args[0]
        else:
            profile = os.path.join(tmp, "audit.mspf")
            if len(args) != 2 or args[0] != "--drums":
                raise SystemExit(__doc__)
            drums = os.path.abspath(args[1])
            subprocess.check_call([sys.executable, os.path.join(HERE, "gen_default_profile.py"), "--blob", profile,
                                   "--drums", drums], stdout=subprocess.DEVNULL, cwd=os.path.join(HERE, ".."))
        m = measure_drums.measure(profile, 100, sorted(drum_spec.SPEC))
    if table:
        for k, d in sorted(m.items()):
            print("%2d %-16s lk %5.1f ab %+5.1f t20 %4.0f f_mid %5.1f cen %4.0f/%4.0f peak %5.0f" % (
                k, drum_spec.SPEC[k]["name"], d["lk_db"], d["ab_db"], d["t20"], d["f_mid"], d["cen_a"], d["cen_b"], d["peak"]))
    result = drum_spec.check_all(m)
    failed = 0
    for key in sorted(k for k in result if k != "kit"):
        if result[key]:
            failed += 1
            print("FAIL %2d %-14s %s" % (key, drum_spec.SPEC[key]["name"], "; ".join(result[key])))
    for line in result.get("kit", []):
        failed += 1
        print("FAIL kit: " + line)
    print("%d of %d keys and relations failed" % (failed, len(drum_spec.SPEC) + 1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
