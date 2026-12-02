"""
Train and evaluate the project's baseline Random Forest fraud model.

Dataset: cooperative_loan_fraud_dataset.csv
Label: is_fraud (1 = synthetic fraud pattern, 0 = non-fraud)
This is a synthetic educational dataset, not real cooperative-society records.
"""
from pathlib import Path
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    classification_report, confusion_matrix, roc_auc_score
)
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.neighbors import NearestNeighbors
import numpy as np
import joblib

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "cooperative_loan_fraud_dataset.csv"
MODEL_PATH = BASE_DIR / "models" / "fraud_detection_model.joblib"
MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

FEATURES = [
    "monthly_income",
    "savings_balance",
    "loan_amount_requested",
    "existing_loans_count",
    "account_age_months",
    "savings_to_loan_ratio",
]
TARGET = "is_fraud"

def manual_smote(X_minority, n_samples, rng, k=5):
    """Small educational SMOTE implementation; call only on training data."""
    if len(X_minority) < 2 or n_samples <= 0:
        return np.empty((0, X_minority.shape[1]))
    k = min(k, len(X_minority) - 1)
    nn = NearestNeighbors(n_neighbors=k + 1).fit(X_minority)
    synthetic = []
    for _ in range(n_samples):
        i = int(rng.integers(0, len(X_minority)))
        neighbours = nn.kneighbors(X_minority[i:i+1], return_distance=False)[0][1:]
        j = int(rng.choice(neighbours))
        gap = rng.uniform(0.0, 1.0)
        synthetic.append(X_minority[i] + gap * (X_minority[j] - X_minority[i]))
    return np.asarray(synthetic)

def main():
    df = pd.read_csv(DATA_PATH)
    X = df[FEATURES].astype(float)
    y = df[TARGET].astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y
    )

    # Resample only the training set to avoid leakage into evaluation.
    train_array = X_train.to_numpy()
    y_array = y_train.to_numpy()
    minority = train_array[y_array == 1]
    majority_count = int((y_array == 0).sum())
    minority_count = int((y_array == 1).sum())
    synthetic = manual_smote(
        minority, max(0, majority_count - minority_count),
        np.random.default_rng(42)
    )

    if len(synthetic):
        X_balanced = np.vstack([train_array, synthetic])
        y_balanced = np.concatenate([y_array, np.ones(len(synthetic), dtype=int)])
    else:
        X_balanced, y_balanced = train_array, y_array

    model = RandomForestClassifier(
        n_estimators=200, max_depth=8, class_weight=None,
        random_state=42, n_jobs=-1
    )
    model.fit(X_balanced, y_balanced)

    predictions = model.predict(X_test)
    probabilities = model.predict_proba(X_test)[:, 1]

    print(f"Dataset rows: {len(df)}")
    print(f"Fraud rows: {int(y.sum())} ({y.mean():.1%})")
    print("\nClassification report:")
    print(classification_report(y_test, predictions, digits=4, zero_division=0))
    print("Confusion matrix [ [TN, FP], [FN, TP] ]:")
    print(confusion_matrix(y_test, predictions))
    print(f"ROC-AUC: {roc_auc_score(y_test, probabilities):.4f}")

    joblib.dump({"model": model, "features": FEATURES}, MODEL_PATH)
    print(f"\nSaved model to: {MODEL_PATH}")

if __name__ == "__main__":
    main()
