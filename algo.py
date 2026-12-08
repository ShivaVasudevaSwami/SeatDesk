import math


def merge_sorted(a, b, key=lambda x: x):
    """Merge two lists already sorted by key into one sorted list (O(n + m))."""
    result = []
    i = 0
    j = 0
    while i < len(a) and j < len(b):
        if key(a[i]) <= key(b[j]):
            result.append(a[i])
            i += 1
        else:
            result.append(b[j])
            j += 1
    result.extend(a[i:])
    result.extend(b[j:])
    return result


def second_highest_fare(fares):
    """Return the second-largest distinct value in fares, or None (O(n))."""
    largest = None
    second = None
    for fare in fares:
        if largest is None or fare > largest:
            if largest is not None and fare != largest:
                second = largest
            largest = fare
        elif fare < largest and (second is None or fare > second):
            second = fare
    return second


def duplicate_bookings(bookings):
    """Return sorted list of (passenger_id, trip_id) pairs occurring more than once."""
    counts = {}
    for booking in bookings:
        pair = (booking["passenger_id"], booking["trip_id"])
        counts[pair] = counts.get(pair, 0) + 1
    return sorted(pair for pair, count in counts.items() if count > 1)


def pairs_for_budget_nested(fares, budget):
    """Return (pairs, comparisons) for i < j with fares[i] + fares[j] == budget (O(n^2))."""
    n = len(fares)
    pairs = []
    comparisons = 0
    for i in range(n):
        for j in range(i + 1, n):
            comparisons += 1
            if fares[i] + fares[j] == budget:
                pairs.append((i, j))
    return pairs, comparisons


def pairs_for_budget_hashed(fares, budget):
    """Return (pairs, lookups) using a hash map of earlier indices (O(n) pass)."""
    seen = {}
    pairs = []
    lookups = 0
    for j, fare in enumerate(fares):
        lookups += 1
        complement = budget - fare
        if complement in seen:
            for i in seen[complement]:
                pairs.append((i, j))
        seen.setdefault(fare, []).append(j)
    pairs.sort()
    return pairs, lookups


def cosine_similarity(a, b):
    """Compute cosine similarity between two numeric vectors without external libraries."""
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(y * y for y in b))
    if mag_a == 0.0 or mag_b == 0.0:
        return 0.0
    return dot / (mag_a * mag_b)
