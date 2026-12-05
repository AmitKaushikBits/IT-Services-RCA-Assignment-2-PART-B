from collections import Counter


def exact_fields(expected, pred, fields):
    return sum(expected.get(k) == pred.get(k) for k in fields) / len(fields)


def macro_f1(labels_true, labels_pred):
    labels = sorted(set(labels_true) | set(labels_pred), key=lambda label: str(label))
    scores = []
    for x in labels:
        tp = sum(a == x and b == x for a, b in zip(labels_true, labels_pred))
        fp = sum(a != x and b == x for a, b in zip(labels_true, labels_pred))
        fn = sum(a == x and b != x for a, b in zip(labels_true, labels_pred))
        scores.append(2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0)
    return sum(scores) / len(scores) if scores else 0
