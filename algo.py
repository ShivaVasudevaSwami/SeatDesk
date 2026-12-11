"""SeatDesk algorithms toolkit (standard library only)."""


def merge_sorted(a, b, key=lambda x: x):
    """Merge two lists already sorted by `key` into a new sorted list in O(n + m) time.

    When two elements have equal keys, the element from `a` is placed first.
    """
    result = []
    i = 0
    j = 0
    len_a = len(a)
    len_b = len(b)

    while i < len_a and j < len_b:
        if key(a[i]) <= key(b[j]):
            result.append(a[i])
            i += 1
        else:
            result.append(b[j])
            j += 1

    if i < len_a:
        result.extend(a[i:])
    if j < len_b:
        result.extend(b[j:])
    return result


def second_highest_fare(fares):
    """Return the second-largest distinct value in `fares`, or None if fewer than two exist."""
    largest = None
    second = None
    for fare in fares:
        if largest is None or fare > largest:
            if largest is not None:
                second = largest
            largest = fare
        elif fare != largest and (second is None or fare > second):
            second = fare
    return second


def duplicate_bookings(bookings):
    """Return sorted (passenger_id, trip_id) pairs that appear more than once."""
    counts: dict[tuple[int, int], int] = {}
    for booking in bookings:
        pair = (booking["passenger_id"], booking["trip_id"])
        counts[pair] = counts.get(pair, 0) + 1
    return sorted(pair for pair, count in counts.items() if count > 1)


def pairs_for_budget_nested(fares, budget):
    """Find all (i, j) with i < j and fares[i] + fares[j] == budget using nested loops."""
    pairs = []
    comparisons = 0
    n = len(fares)
    for i in range(n):
        for j in range(i + 1, n):
            comparisons += 1
            if fares[i] + fares[j] == budget:
                pairs.append((i, j))
    return pairs, comparisons


def pairs_for_budget_hashed(fares, budget):
    """Find all (i, j) with i < j and fares[i] + fares[j] == budget using a hash map."""
    seen: dict[int, list[int]] = {}
    pairs = []
    lookups = 0
    for j, fare in enumerate(fares):
        complement = budget - fare
        lookups += 1
        earlier_indices = seen.get(complement)
        if earlier_indices is not None:
            for i in earlier_indices:
                pairs.append((i, j))
        seen.setdefault(fare, []).append(j)
    pairs.sort()
    return pairs, lookups


def cosine_similarity(a, b) -> float:
    """Compute cosine similarity between two numeric vectors; return 0.0 if either norm is 0."""
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = sum(x * x for x in a) ** 0.5
    mag_b = sum(y * y for y in b) ** 0.5
    if mag_a == 0.0 or mag_b == 0.0:
        return 0.0
    return dot / (mag_a * mag_b)
