"""Fraud detection for the Cooperative Society Loan Management System.

Uses rule-based checks plus a trained model when available; otherwise it falls
back to rule-based scoring.
"""
from pathlib import Path

try:
    import joblib
    import pandas as pd
except ImportError:
    joblib = None
    pd = None

MODEL_PATH = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "fraud_detection_model.joblib"
)


def _load_fraud_model():
    """Load the trained model saved by train_model.py, if available."""
    if joblib is None or not MODEL_PATH.exists():
        print(f"[Fraud Detection] Model not found; using rules only: {MODEL_PATH}")
        return None

    try:
        artifact = joblib.load(MODEL_PATH)
        if isinstance(artifact, dict):
            model = artifact.get("model")
            if model is None:
                print("[Fraud Detection] Model artifact has no 'model' entry; using rules only.")
            return model
        return artifact
    except Exception as exc:
        print(f"[Fraud Detection] Could not load trained model; using rules only: {exc}")
        return None


_FRAUD_MODEL = _load_fraud_model()


def safe_float(value, default=0.0):

    """Safely convert a value to float."""

    try:

        if value is None or str(value).strip() == "":

            return default

        return float(value)

    except (ValueError, TypeError):

        return default

def safe_int(value, default=0):

    """Safely convert a value to integer."""

    try:

        if value is None or str(value).strip() == "":

            return default

        return int(float(value))

    except (ValueError, TypeError):

        return default

def get_value(data, key, default=None):

    """Safely get a value from sqlite3.Row or dictionary."""

    try:

        return data[key]

    except (KeyError, IndexError, TypeError):

        return default

def calculate_fraud_risk(

    application,

    member,

    existing_loans_count=0,

    account_age_months=0,

    duplicate_applications_count=0

):

    """

    Calculate fraud risk for a loan application.

    Fraud indicators:

    1. Duplicate National ID / repeated applications

    2. Multiple existing loans

    3. High loan-to-income ratio

    4. New member account

    5. Very large loan request

    6. Suspicious borrowing pattern

    """

    # ========================================================

    # READ APPLICATION DATA

    # ========================================================

    amount = safe_float(

        get_value(application, "amount_requested", 0)

    )

    income = safe_float(

        get_value(application, "monthly_income", 0)

    )

    application_existing_loans = safe_int(

        get_value(application, "existing_loans_count", 0)

    )

    collateral_value = safe_float(

        get_value(application, "collateral_value", 0)

    )

    # ========================================================

    # READ MEMBER DATA

    # ========================================================

    member_income = safe_float(

        get_value(member, "monthly_income", income)

    )

    national_id = str(

        get_value(member, "national_id", "")

        or get_value(application, "national_id", "")

        or ""

    ).strip()

    # Use member income if available

    if member_income > 0:

        income = member_income

    # Combine database loan count with application information

    actual_existing_loans = max(

        safe_int(existing_loans_count),

        application_existing_loans

    )

    account_age_months = safe_int(account_age_months)

    duplicate_applications_count = safe_int(

        duplicate_applications_count

    )

    # ========================================================

    # INITIAL VALUES

    # ========================================================

    rule_score = 0

    fraud_flags = []

    explanation_parts = []

    duplicate_id_flag = 0

    high_loan_ratio_flag = 0

    new_account_flag = 0

    multiple_loans_flag = 0

    suspicious_transaction_flag = 0

    # ========================================================

    # RULE 1

    # DUPLICATE / REPEATED APPLICATIONS

    # ========================================================

    # If this member has already submitted another application,

    # flag repeated borrowing behaviour.

    if duplicate_applications_count >= 1:

        duplicate_id_flag = 1

        # First duplicate = 25 points

        # More repeated applications = stronger risk

        duplicate_points = min(

            25 + ((duplicate_applications_count - 1) * 10),

            40

        )

        rule_score += duplicate_points

        fraud_flags.append(

            "Repeated loan applications detected"

        )

        explanation_parts.append(

            f"This member has submitted "

            f"{duplicate_applications_count} previous loan "

            f"application(s)."

        )

    # ========================================================

    # RULE 2

    # HIGH LOAN TO INCOME RATIO

    # ========================================================

    if income <= 0:

        high_loan_ratio_flag = 1

        rule_score += 25

        fraud_flags.append(

            "No valid monthly income provided"

        )

        explanation_parts.append(

            "Monthly income is missing or zero."

        )

    else:

        loan_income_ratio = amount / income

        if loan_income_ratio > 10:

            high_loan_ratio_flag = 1

            rule_score += 25

            fraud_flags.append(

                "Very high loan-to-income ratio"

            )

            explanation_parts.append(

                f"Requested loan is approximately "

                f"{loan_income_ratio:.1f} times the monthly income."

            )

        elif loan_income_ratio > 5:

            high_loan_ratio_flag = 1

            rule_score += 15

            fraud_flags.append(

                "High loan-to-income ratio"

            )

            explanation_parts.append(

                f"Requested loan is approximately "

                f"{loan_income_ratio:.1f} times the monthly income."

            )

    # ========================================================

    # RULE 3

    # MULTIPLE EXISTING LOANS

    # ========================================================

    if actual_existing_loans >= 3:

        multiple_loans_flag = 1

        rule_score += 20

        fraud_flags.append(

            "Multiple existing loans"

        )

        explanation_parts.append(

            f"Member already has "

            f"{actual_existing_loans} existing loan(s)."

        )

    elif actual_existing_loans >= 2:

        multiple_loans_flag = 1

        rule_score += 10

        fraud_flags.append(

            "Several existing loans"

        )

        explanation_parts.append(

            f"Member already has "

            f"{actual_existing_loans} existing loan(s)."

        )

    # ========================================================

    # RULE 4

    # NEW ACCOUNT

    # ========================================================

    if account_age_months < 6:

        new_account_flag = 1

        rule_score += 15

        fraud_flags.append(

            "New member account"

        )

        explanation_parts.append(

            f"Member account is only "

            f"{account_age_months} month(s) old."

        )

    # ========================================================

    # RULE 5

    # VERY LARGE LOAN

    # ========================================================

    if income > 0:

        if amount > income * 15:

            suspicious_transaction_flag = 1

            rule_score += 20

            fraud_flags.append(

                "Unusually large loan request"

            )

            explanation_parts.append(

                "Requested amount is unusually large "

                "compared with monthly income."

            )

        elif amount > income * 10:

            suspicious_transaction_flag = 1

            rule_score += 10

            fraud_flags.append(

                "Large loan request"

            )

            explanation_parts.append(

                "Requested loan amount is high compared "

                "with monthly income."

            )

    # ========================================================

    # RULE 6

    # COLLATERAL CHECK

    # ========================================================

    if collateral_value > 0 and amount > collateral_value * 1.5:

        suspicious_transaction_flag = 1

        rule_score += 10

        fraud_flags.append(

            "Loan amount exceeds collateral value"

        )

        explanation_parts.append(

            "Requested loan is significantly higher "

            "than the declared collateral value."

        )

    # ========================================================

    # LIMIT RULE SCORE

    # ========================================================

    rule_score = min(rule_score, 100)

    # ========================================================

    # ML SCORE: use the trained model when available; otherwise safely fall back.
    ml_score = float(rule_score)
    model_status = "fallback_rules"

    if _FRAUD_MODEL is not None and pd is not None:
        savings_balance = safe_float(
            get_value(member, "savings_balance", 0)
        )
        savings_to_loan_ratio = (
            savings_balance / amount if amount > 0 else 0.0
        )

        # These names and order match FEATURES in train_model.py.
        model_features = pd.DataFrame([{
            "monthly_income": income,
            "savings_balance": savings_balance,
            "loan_amount_requested": amount,
            "existing_loans_count": actual_existing_loans,
            "account_age_months": account_age_months,
            "savings_to_loan_ratio": savings_to_loan_ratio,
        }])

        try:
            probabilities = _FRAUD_MODEL.predict_proba(model_features)
            ml_score = round(float(probabilities[0][1]) * 100, 2)
            model_status = "trained_model"
        except Exception as exc:
            # Do not let a model mismatch crash the loan application workflow.
            ml_score = float(rule_score)
            model_status = "fallback_rules"
            print(
                "[Fraud Detection] Model prediction failed; "
                f"using rule score instead: {exc}"
            )

    # ========================================================

    # FINAL RISK SCORE

    # ========================================================

    final_risk_score = (

        (rule_score * 0.70) +

        (ml_score * 0.30)

    )

    final_risk_score = round(

        min(final_risk_score, 100),

        2

    )

    # ========================================================

    # RISK LEVEL

    # ========================================================

    if final_risk_score >= 70:

        risk_level = "High"

    elif final_risk_score >= 40:

        risk_level = "Medium"

    else:

        risk_level = "Low"

    # ========================================================

    # EXPLANATION

    # ========================================================

    if explanation_parts:

        explanation = " ".join(

            explanation_parts

        )

    else:

        explanation = (

            "No major fraud indicators detected."

        )

    # ========================================================

    # RETURN RESULT

    # ========================================================

    return {

        "rule_score": round(

            rule_score,

            2

        ),

        "ml_score": round(

            ml_score,

            2

        ),

        "model_status": model_status,

        "final_risk_score": final_risk_score,

        "risk_level": risk_level,

        "duplicate_id_flag": duplicate_id_flag,

        "high_loan_ratio_flag": high_loan_ratio_flag,

        "new_account_flag": new_account_flag,

        "multiple_loans_flag": multiple_loans_flag,

        "suspicious_transaction_flag":

            suspicious_transaction_flag,

        "fraud_flags": fraud_flags,

        "explanation": explanation

    }
