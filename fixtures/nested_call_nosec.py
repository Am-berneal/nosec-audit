import random


def seed_value():
    return 42


# Reproduces https://github.com/PyCQA/bandit/issues/1033 : Black wraps
# the outer call across multiple lines, the nosec sits on the closing
# line, but the actually-flagged node is the *nested* random.randint()
# call, which is a single-line sub-expression that never reaches the
# nosec comment's line under Bandit's own resolution. seed_value()
# itself is not a flagged function, so there's exactly one finding.
a = seed_value(
    random.randint(0, 1),
)  # nosec B311
