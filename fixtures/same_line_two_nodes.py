import random


def seed_value():
    return 42


a = seed_value(
    random.randint(0, 1), random.choice([1, 2]),
)  # nosec
