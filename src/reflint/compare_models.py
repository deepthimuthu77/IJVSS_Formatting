"""Compare Naive Bayes and Logistic Regression on one fixed stratified split."""
import argparse
import json
from pathlib import Path


def main():
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
        from sklearn.model_selection import train_test_split
        from sklearn.naive_bayes import MultinomialNB
    except ImportError as exc:
        raise SystemExit('Install dependencies first: python3 -m pip install -r requirements.txt') from exc
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('dataset',type=Path); args=parser.parse_args()
    rows=json.loads(args.dataset.read_text(encoding='utf8'))
    pairs=[(r.get('original_reference',''),r.get('reference_type')) for r in rows if r.get('original_reference') and r.get('reference_type')]
    texts, labels=zip(*pairs)
    x_train,x_test,y_train,y_test=train_test_split(texts,labels,test_size=.2,random_state=42,stratify=labels)
    vectorizer=TfidfVectorizer(analyzer='char',ngram_range=(3,5),sublinear_tf=True)
    train=vectorizer.fit_transform(x_train); test=vectorizer.transform(x_test)
    results={}
    for name,model in [('naive_bayes',MultinomialNB(alpha=.1)),('logistic_regression',LogisticRegression(max_iter=2000,class_weight='balanced',random_state=42))]:
        model.fit(train,y_train); prediction=model.predict(test); classes=sorted(set(labels))
        results[name]={'accuracy':round(float(accuracy_score(y_test,prediction)),3),'macro_f1':round(float(f1_score(y_test,prediction,average='macro')),3),'confusion_matrix':confusion_matrix(y_test,prediction,labels=classes).tolist()}
    print(json.dumps({'records':len(pairs),'train':len(x_train),'test':len(x_test),'classes':classes,'models':results},indent=2))


if __name__=='__main__': main()
