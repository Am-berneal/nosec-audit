import random


def seed_value():
    return 42


# Same shape as nested_call_nosec.py but with NO nosec comment at all.
# This is the control: the finding must still be reported. If our
# resolver suppressed this too, it would prove we're over-suppressing
# (false negatives), not fixing anything.
a = seed_value(
    random.randint(0, 1),
)
