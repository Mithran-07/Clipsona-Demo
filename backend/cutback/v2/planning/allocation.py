"""Bounded duration recovery on nonrepeating picture clocks."""

from array import array
from collections import defaultdict


def shot_cost(candidate, preferences):
    if not candidate.has_audio:
        return 1
    return 1 + int(preferences.source_audio == "mute") + int(preferences.source_gain != 1000)


def capacity_ranges(pool, keys, preferences, budget, goal):
    """Maximize covered positions, then minimize cost. Returned ranges stay inside their evidence.

    Lay picture clocks end-to-end. At endpoint r either skip the position or take a suffix
    [k,r) of a candidate ending there, after the best cheaper prefix ending at k.
    An optimal coverage can extend its last interval to its right edge, trimming later
    overlapping intervals from the left. The final editorial sequence may reorder disjoint picks.
    """
    sizes = {}
    for c, _, end, _, _ in pool:
        picture = keys[c.asset_id]
        sizes[picture] = max(sizes.get(picture, 0), end)
    offsets = {}
    width = 0
    for picture, size in sizes.items():
        offsets[picture] = width
        width += size
    ends = defaultdict(list)
    # Prefer stronger technical evidence on otherwise identical feasible paths.
    for i, (c, start, end, _, _) in sorted(enumerate(pool), key=lambda v: (v[1][4], -v[1][3], v[0])):
        offset = offsets[keys[c.asset_id]]
        ends[offset + end].append((i, offset + start, shot_cost(c, preferences)))

    scores = [array("H", [0]) * (width + 1)]
    choices = []
    for allowance in range(1, budget + 1):
        row = array("H", [0]) * (width + 1)
        picks = {}
        for end in range(1, width + 1):
            best = row[end - 1]
            for i, start, cost in ends.get(end, ()):
                if cost > allowance:
                    continue
                prior = scores[allowance - cost]
                for k in range(start, end):
                    value = prior[k] + end - k
                    if value > best:
                        best = value
                        picks[end] = (i, k, cost)
            row[end] = best
        scores.append(row)
        choices.append(picks)
        if row[width] >= goal:
            break
    result = []
    end = width
    while end and allowance:
        pick = choices[allowance - 1].get(end)
        if pick is None:
            end -= 1
            continue
        i, left, cost = pick
        c, _, _, score, priority = pool[i]
        offset = offsets[keys[c.asset_id]]
        result.append((c, left - offset, end - offset, score, priority))
        end = left
        allowance -= cost
    return result[::-1]
