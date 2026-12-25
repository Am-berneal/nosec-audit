import random


def seed_value():
    return 42


# Same shape, but the nosec names a DIFFERENT test id (B101, not the
# B311 that actually fires). This must NOT be suppressed: a specific
# nosec should only suppress the test(s) it names, even via the
# enclosing-statement fallback.
a = seed_value(
    random.randint(0, 1),
)  # nosec B101
