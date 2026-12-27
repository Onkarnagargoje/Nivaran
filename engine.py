"""Local supervised concept vectors, case memory and policy."""

import math, re
from collections import Counter
from datetime import date
from pathlib import Path


def words(s):
    return Counter(re.findall(r"[a-z]{3,}", s.lower())) - Counter(
        {
            k: 100
            for k in "the and has for from was near with not have are this our there".split()
        }
    )


def unit(v):
    length = math.sqrt(sum(x * x for x in v)) or 1
    return [x / length for x in v]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


class Engine:
    def __init__(self, cats, history):
        self.cats = cats
        self.keys = list(cats)
        self.terms = {}
        for line in Path("terms.txt").read_text(encoding="utf8").splitlines():
            key, terms = line.split(" ", 1)
            self.terms[key] = terms.split("|")
        counts = {k: words(c["subcategory"]) for k, c in cats.items()}
        df = Counter()
        self.days = {k: [] for k in cats}
        for h in history:
            k = h["category_id"]
            w = words(h["complaint_text"])
            counts[k].update(w)
            df.update(w.keys())
            if h["resolution_date"]:
                self.days[k].append(
                    (
                        date.fromisoformat(h["resolution_date"])
                        - date.fromisoformat(h["submission_date"])
                    ).days
                )
        self.idf = {w: math.log((1 + len(history)) / (1 + n)) for w, n in df.items()}
        self.centres = [self.vector(w) for w in counts.values()]
        self.index = []
        for h in history:
            v, _ = self.embed(h["complaint_text"])
            self.index.append(
                (
                    unit(
                        [x + int(k == h["category_id"]) for x, k in zip(v, self.keys)]
                    ),
                    h,
                )
            )

    def vector(self, w):
        d = {k: math.sqrt(n) * self.idf.get(k, 1) for k, n in w.items()}
        norm = math.sqrt(sum(x * x for x in d.values())) or 1
        return {k: v / norm for k, v in d.items()}

    def embed(self, text):
        q = self.vector(words(text))
        hits = [
            k
            for k in self.keys
            if any(t in text.lower() for t in self.terms.get(k, []))
        ]
        return (
            unit(
                [
                    sum(x * c.get(w, 0) for w, x in q.items()) + 0.85 * (k in hits)
                    for k, c in zip(self.keys, self.centres)
                ]
            ),
            hits,
        )

    def assess(self, text, chosen=""):
        v, hits = self.embed(text)
        rank = sorted(
            self.keys, key=lambda k: (k in hits, v[self.keys.index(k)]), reverse=True
        )

        def protected(k):
            c = self.cats[k]
            return c["sensitive"] == "True" or c["identity_hiding"] == "True"

        predicted = next((k for k in rank if k in hits and protected(k)), rank[0])
        k = chosen or predicted
        c = self.cats[k]
        confidence = (
            92
            if hits == [k]
            else (
                56 if hits else (min(69, round(max(v) * 70)) if k == predicted else 0)
            )
        )
        blocked = protected(k) or protected(predicted) or any(map(protected, hits))
        reason = (
            "Protected category"
            if blocked
            else (
                "Master disallows automation"
                if c["auto_resolution_allowed"] != "True"
                else (
                    "Uncertain or conflicting category"
                    if confidence < 80
                    else "Eligible for routine handling"
                )
            )
        )
        evidence = []
        for score, h in sorted(
            ((dot(v, u), h) for u, h in self.index), key=lambda z: -z[0]
        )[:3]:
            if score > 0.15:
                evidence.append(
                    dict(
                        id=h["grievance_id"],
                        match=round(score * 100),
                        issue=h["complaint_text"],
                        result=h["resolution_text"] or h["status"],
                    )
                )
        urgent = bool(
            re.search("urgent|immediate|तातडी|तुरंत|लगेच|accident|injur", text, re.I)
        )
        many = bool(
            re.search("entire|whole|families|village|संपूर्ण|गावभर|पूरा|कई", text, re.I)
        )
        priority = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
        level = max(
            priority.index(self.cats[i]["default_priority"])
            for i in {k, predicted, *hits}
        )
        durations = self.days[k]
        late = sum(x > int(c["sla_days"]) for x in durations)
        return dict(
            category=k,
            suggestion=predicted,
            confidence=confidence,
            protected=blocked,
            manual=not reason.startswith("Eligible"),
            reason=reason,
            vector=v,
            evidence=evidence,
            sentiment=(
                "Distressed"
                if urgent or blocked
                else (
                    "Frustrated"
                    if re.search("again|still|days|पुन्हा|दिवस|दिन", text, re.I)
                    else "Neutral"
                )
            ),
            priority=priority[min(3, level + urgent + many)],
            urgent=urgent,
            many=many,
            late=late,
            sample=len(durations),
            risk=round(100 * late / max(1, len(durations))),
        )

    def search_history(self, query="", category="", limit=15):
        q = query.strip()
        if not q:
            rows = [
                (1.0, h)
                for _, h in self.index
                if not category or h["category_id"] == category
            ][:limit]
        else:
            v, _ = self.embed(q)
            ql = q.lower()
            scored = []
            for u, h in self.index:
                if category and h["category_id"] != category:
                    continue
                score = dot(v, u)
                if ql in h["complaint_text"].lower() or ql in h["broad_location_taluka"].lower() or ql in h["grievance_id"].lower():
                    score = max(score, 0.85)
                if score > 0.12:
                    scored.append((score, h))
            rows = sorted(scored, key=lambda z: -z[0])[:limit]
        return [
            dict(
                id=h["grievance_id"],
                match=round(score * 100),
                text=h["complaint_text"],
                category_id=h["category_id"],
                category=h["category"],
                subcategory=h["subcategory"],
                department_id=h["department_id"],
                taluka=h["broad_location_taluka"],
                locality=h["broad_location_locality"],
                submission_date=h["submission_date"],
                resolution_date=h["resolution_date"],
                status=h["status"],
                resolution_text=h["resolution_text"],
                priority=h["priority"],
                sla_days=h["sla_days"],
                sensitive=h["sensitive"],
                identity_hiding=h["identity_hiding"],
                resolution_actor=h["resolution_actor"],
                ai_auto_closed=h["ai_auto_closed"],
            )
            for score, h in rows
        ]
