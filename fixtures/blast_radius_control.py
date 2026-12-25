import random
import subprocess

# Two UNRELATED security issues sharing one enclosing statement (a
# list literal). The author reviewed the random.randint() call and
# meant the bare nosec for it alone -- they never looked at the
# un-reviewed subprocess call sitting a couple of lines above the
# closing bracket.
#
# This is the case that defeats a naive "widen to the whole enclosing
# statement" fix: both findings live in the same statement, so a
# blanket nosec on the closing line would wrongly suppress BOTH,
# silently hiding a real command-injection finding. Correct behavior:
# refuse to widen for either finding, and leave both reported.
stuff = [
    random.randint(0, 1),
    subprocess.Popen("rm -rf /tmp/data", shell=True),
]  # nosec
