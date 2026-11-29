# Copyright (c) 2026 eirros. All rights reserved.
# Custom contributions; see the project LICENSE.txt and retained third-party notices.
"""Match the ACT12 server's experience-based SP awards."""


def parse_skill_point_gains(text):
    lines = [line.split('//', 1)[0].strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if len(lines) < 4 or lines[0] != '[sp table]' or lines[-1] != '[/sp table]':
        raise ValueError('Invalid skill point table')
    points = []
    for level, line in enumerate(lines[1:-1], 1):
        entry_level, amount = map(int, line.split())
        if entry_level != level or not 0 <= amount <= 65535:
            raise ValueError('Invalid skill point table entry')
        points.append(amount)
    if points[0] != 0:
        raise ValueError('Level 1 must start with zero earned SP')
    return tuple(points[1:])


def earned_skill_points(experience, thresholds, gains):
    total = lower = 0
    for upper, points in zip(thresholds, gains):
        width = upper - lower
        if width <= 0:
            raise ValueError('Experience thresholds must be increasing')
        total += (min(experience, upper) - lower) * points // width
        if experience < upper:
            break
        lower = upper
    return total
