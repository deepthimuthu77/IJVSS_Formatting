"""Small explainable reference-type classifier using only the Python standard library."""
import argparse
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path


def tokens(text):
    words = re.findall(r'[a-z0-9]+', text.lower())
    chars = [text.lower()[i:i+3] for i in range(max(0, len(text)-2))]
    return words + chars


class NaiveBayes:
    def __init__(self):
        self.labels = []
        self.prior = {}
        self.counts = {}
        self.total = {}
        self.vocabulary = set()

    def fit(self, rows):
        labels = Counter(r['label'] for r in rows)
        self.labels = sorted(labels)
        self.vocabulary = set()
        self.counts = {label: Counter() for label in self.labels}
        for row in rows:
            terms = tokens(row['text']); self.vocabulary.update(terms)
            self.counts[row['label']].update(terms)
        self.total = {label: sum(counts.values()) for label, counts in self.counts.items()}
        n = len(rows)
        self.prior = {label: math.log((labels[label] + 1) / (n + len(self.labels))) for label in self.labels}
        return self

    def predict(self, text):
        terms = tokens(text); size = len(self.vocabulary)
        scores = {}
        for label in self.labels:
            scores[label] = self.prior[label] + sum(
                math.log((self.counts[label][term] + 1) / (self.total[label] + size))
                for term in terms)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        return ranked[0][0], ranked[0][1] - ranked[1][1] if len(ranked) > 1 else 99.0

    def dump(self, path):
        path.write_text(json.dumps({'labels': self.labels, 'prior': self.prior,
                                    'counts': {k: dict(v) for k,v in self.counts.items()},
                                    'total': self.total, 'vocabulary': sorted(self.vocabulary)}, indent=2), encoding='utf8')


def load_rows(path):
    data = json.loads(path.read_text(encoding='utf8'))
    rows=[]
    for record in data:
        label=record.get('reference_type')
        text=record.get('original_reference','')
        if label and text: rows.append({'label':label,'text':text})
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--model', type=Path, default=Path('data/reference_type_model.json'))
    parser.add_argument('--seed', type=int, default=42)
    args=parser.parse_args(); rows=load_rows(args.dataset)
    random.Random(args.seed).shuffle(rows)
    split=max(1, int(len(rows)*.2)); test=rows[:split]; train=rows[split:]
    model=NaiveBayes().fit(train)
    correct=sum(model.predict(row['text'])[0] == row['label'] for row in test)
    labels=sorted({row['label'] for row in rows})
    matrix={label: Counter() for label in labels}
    for row in test: matrix[row['label']][model.predict(row['text'])[0]] += 1
    model.fit(rows); args.model.parent.mkdir(parents=True,exist_ok=True); model.dump(args.model)
    print(json.dumps({'records':len(rows),'train':len(train),'test':len(test),
                      'accuracy':round(correct/len(test),3),'labels':labels,
                      'confusion_matrix':{k:dict(v) for k,v in matrix.items()},
                      'model':str(args.model)}, indent=2))


if __name__ == '__main__': main()
