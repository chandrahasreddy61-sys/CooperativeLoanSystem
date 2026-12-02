from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from functools import wraps
from database import get_connection, initialize_database
from datetime import datetime
import math

# APP CONFIGURATION
# ============================================================

app = Flask(__name__)
app.secret_key = "cooperative-loan-system-dev-key"

initialize_database()


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def safe_float(value, default=0.0):
    try:
        if value is None or str(value).strip() == "":
            return default
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default=0):
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(value))
    except (ValueError, TypeError):
        return default


def get_current_member(connection):
    """Return the member record linked to the logged-in user, if any."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    return connection.execute(
        "SELECT * FROM members WHERE user_id = ?",
        (user_id,)
    ).fetchone()


def get_existing_loan_count(connection, member_id):
    row = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM loans
        WHERE member_id = ?
          AND LOWER(status) IN ('active', 'completed')
        """,
        (member_id,)
    ).fetchone()
    return safe_int(row["count"] if row else 0)


def get_previous_application_count(connection, member_id, application_id=None):
    if application_id is None:
        row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM loan_applications
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchone()
    else:
        row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM loan_applications
            WHERE member_id = ?
              AND id != ?
            """,
            (member_id, application_id)
        ).fetchone()
    return safe_int(row["count"] if row else 0)


def normalize_fraud_result(result, duplicate_applications_count=0):
    result = dict(result or {})

    rule_score = safe_float(result.get("rule_score"))
    ml_score = safe_float(result.get("ml_score"))
    final_score = safe_float(
        result.get("final_risk_score"),
        rule_score
    )

    explanation = str(
        result.get("explanation") or ""
    ).strip()

    duplicate_apps = safe_int(
        duplicate_applications_count
    )

    # Repeated applications from the same member are a fraud
    # indicator. This guarantees the project detects the case
    # even if the fraud module does not add the flag itself.
    if duplicate_apps > 0:

        duplicate_text = (
            "Repeated loan applications from the same member"
        )

        if duplicate_text.lower() not in explanation.lower():

            if explanation:
                explanation += "; " + duplicate_text
            else:
                explanation = duplicate_text

        repeated_score = min(
            25,
            duplicate_apps * 15
        )

        if repeated_score > 0 and final_score < 70:
            final_score = min(
                100,
                final_score + repeated_score
            )

        if final_score >= 70:
            risk_level = "High"
        elif final_score >= 40:
            risk_level = "Medium"
        else:
            risk_level = "Low"

        result["multiple_loans_flag"] = 1

    else:
        risk_level = result.get(
            "risk_level",
            "Low"
        )

    result["rule_score"] = min(
        rule_score,
        100
    )

    result["ml_score"] = ml_score

    result["final_risk_score"] = min(
        final_score,
        100
    )

    result["risk_level"] = risk_level

    result["explanation"] = (
        explanation
        or "No major suspicious indicators detected."
    )

    result["duplicate_id_flag"] = safe_int(
        result.get("duplicate_id_flag")
    )

    result["high_loan_ratio_flag"] = safe_int(
        result.get("high_loan_ratio_flag")
    )

    result["new_account_flag"] = safe_int(
        result.get("new_account_flag")
    )

    result["multiple_loans_flag"] = safe_int(
        result.get("multiple_loans_flag")
    )

    result["suspicious_transaction_flag"] = safe_int(
        result.get("suspicious_transaction_flag")
    )

    return result


def insert_fraud_assessment(connection, application_id, fraud_result):

    connection.execute(
        """
        INSERT INTO fraud_assessments (
            application_id,
            rule_score,
            ml_score,
            final_risk_score,
            risk_level,
            duplicate_id_flag,
            high_loan_ratio_flag,
            new_account_flag,
            multiple_loans_flag,
            suspicious_transaction_flag,
            explanation
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            safe_float(
                fraud_result.get("rule_score")
            ),
            safe_float(
                fraud_result.get("ml_score")
            ),
            safe_float(
                fraud_result.get("final_risk_score")
            ),
            fraud_result.get(
                "risk_level",
                "Low"
            ),
            safe_int(
                fraud_result.get(
                    "duplicate_id_flag"
                )
            ),
            safe_int(
                fraud_result.get(
                    "high_loan_ratio_flag"
                )
            ),
            safe_int(
                fraud_result.get(
                    "new_account_flag"
                )
            ),
            safe_int(
                fraud_result.get(
                    "multiple_loans_flag"
                )
            ),
            safe_int(
                fraud_result.get(
                    "suspicious_transaction_flag"
                )
            ),
            fraud_result.get(
                "explanation",
                ""
            )
        )
    )


def calculate_emi(
    principal,
    annual_interest_rate,
    tenure_months
):

    principal = safe_float(
        principal
    )

    annual_interest_rate = safe_float(
        annual_interest_rate
    )

    tenure_months = safe_int(
        tenure_months
    )

    if principal <= 0 or tenure_months <= 0:
        return 0.0

    monthly_rate = (
        annual_interest_rate
        / 12
        / 100
    )

    if monthly_rate == 0:
        return round(
            principal / tenure_months,
            2
        )

    emi = (
        principal
        * monthly_rate
        * (1 + monthly_rate) ** tenure_months
        / (
            (1 + monthly_rate) ** tenure_months
            - 1
        )
    )

    return round(
        emi,
        2
    )


# ============================================================
# AUTHENTICATION
# ============================================================

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            return redirect(
                url_for("login")
            )

        return function(
            *args,
            **kwargs
        )

    return wrapper


def role_required(*allowed_roles):

    def decorator(function):

        @wraps(function)
        def wrapper(*args, **kwargs):

            if "user_id" not in session:
                return redirect(
                    url_for("login")
                )
            print(
                "PERMISSION DEBUG:",
                "username =", session.get("username"),
                "user_id =", session.get("user_id"),
                "role =", repr(session.get("role")),
                "allowed_roles =", allowed_roles
)
            if session.get("role") not in allowed_roles:

                flash(
                    "You do not have permission to access this page.",
                    "danger"
                )

                return redirect(
                    url_for("dashboard")
                )

            return function(
                *args,
                **kwargs
            )

        return wrapper

    return decorator


# ============================================================
# HOME
# ============================================================

@app.route("/")
def home():

    if "user_id" in session:
        return redirect(
            url_for("dashboard")
        )

    return redirect(
        url_for("login")
    )


# ============================================================
# LOGIN
# ============================================================

@app.route(
    "/login",
    methods=["GET", "POST"]
)
def login():

    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )

        if not username or not password:

            flash(
                "Please enter username and password.",
                "danger"
            )

            return render_template(
                "login.html"
            )

        connection = get_connection()

        user = connection.execute(
            """
            SELECT *
            FROM users
            WHERE username = ?
              AND password = ?
            """,
            (
                username,
                password
            )
        ).fetchone()

        connection.close()

        if user:

            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]

            flash(
                "Login successful.",
                "success"
            )

            return redirect(
                url_for("dashboard")
            )

        flash(
            "Invalid username or password.",
            "danger"
        )

    return render_template(
        "login.html"
    )


# ============================================================
# LOGOUT
# ============================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("login")
    )


# ============================================================
# DASHBOARD
# ============================================================

@app.route("/dashboard")
@login_required
def dashboard():

    connection = get_connection()

    # Members receive a separate dashboard and never receive global statistics.
    if session.get("role") == "member":
        member = get_current_member(connection)
        if not member:
            connection.close()
            return render_template(
                "member_dashboard.html",
                member=None,
                applications=[],
                loans=[],
                repayments=[],
                stats={}
            )

        member_id = member["id"]
        applications = connection.execute(
            """
            SELECT la.*, fa.final_risk_score, fa.risk_level
            FROM loan_applications la
            LEFT JOIN fraud_assessments fa ON fa.application_id = la.id
            WHERE la.member_id = ?
            ORDER BY la.id DESC LIMIT 5
            """,
            (member_id,)
        ).fetchall()
        member_loans = connection.execute(
            """
            SELECT * FROM loans WHERE member_id = ? ORDER BY id DESC
            """,
            (member_id,)
        ).fetchall()
        member_repayments = connection.execute(
            """
            SELECT r.*, l.principal_amount, l.emi_amount
            FROM repayments r
            JOIN loans l ON r.loan_id = l.id
            WHERE l.member_id = ?
            ORDER BY r.due_date ASC LIMIT 5
            """,
            (member_id,)
        ).fetchall()
        stats = {
            "applications": connection.execute(
                "SELECT COUNT(*) AS n FROM loan_applications WHERE member_id = ?",
                (member_id,)
            ).fetchone()["n"],
            "loans": connection.execute(
                "SELECT COUNT(*) AS n FROM loans WHERE member_id = ?",
                (member_id,)
            ).fetchone()["n"],
            "pending": connection.execute(
                "SELECT COUNT(*) AS n FROM loan_applications WHERE member_id = ? AND LOWER(status) = 'pending'",
                (member_id,)
            ).fetchone()["n"],
            "outstanding": connection.execute(
                "SELECT COALESCE(SUM(outstanding_amount), 0) AS n FROM loans WHERE member_id = ?",
                (member_id,)
            ).fetchone()["n"]
        }
        connection.close()
        return render_template(
            "member_dashboard.html",
            member=member,
            applications=applications,
            loans=member_loans,
            repayments=member_repayments,
            stats=stats
        )

    # Only admin/officer users may see the organization-wide dashboard.
    if session.get("role") not in ("admin", "officer"):
        connection.close()
        session.clear()
        flash("Please sign in with an authorized account.", "danger")
        return redirect(url_for("login"))

    stats = {}

    stats["members"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM members
        """
    ).fetchone()["count"]

    stats["applications"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM loan_applications
        """
    ).fetchone()["count"]

    stats["pending"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM loan_applications
        WHERE LOWER(status) = 'pending'
        """
    ).fetchone()["count"]

    stats["approved"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM loan_applications
        WHERE LOWER(status) = 'approved'
        """
    ).fetchone()["count"]

    stats["fraud_alerts"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM fraud_assessments
        WHERE LOWER(risk_level) = 'high'
        """
    ).fetchone()["count"]

    stats["loans"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM loans
        """
    ).fetchone()["count"]

    stats["total_repaid"] = connection.execute(
        """
        SELECT COALESCE(
            SUM(amount_paid),
            0
        ) AS total
        FROM repayments
        """
    ).fetchone()["total"]

    stats["total_disbursed"] = connection.execute(
        """
        SELECT COALESCE(
            SUM(principal_amount),
            0
        ) AS total
        FROM loans
        """
    ).fetchone()["total"]

    stats["total_outstanding"] = connection.execute(
        """
        SELECT COALESCE(
            SUM(outstanding_amount),
            0
        ) AS total
        FROM loans
        """
    ).fetchone()["total"]

    stats["pending_repayments"] = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM repayments
        WHERE LOWER(status) = 'pending'
        """
    ).fetchone()["count"]

    connection.close()

    return render_template(
        "dashboard.html",
        stats=stats
    )


# ============================================================
# MEMBERS
# ============================================================

@app.route("/members")
@role_required("admin", "officer")
def members():

    connection = get_connection()

    members_list = connection.execute(
        """
        SELECT *
        FROM members
        ORDER BY id DESC
        """
    ).fetchall()

    connection.close()

    return render_template(
        "members.html",
        members=members_list
    )


# ============================================================
# ADD MEMBER
# ============================================================

@app.route("/members/add", methods=["GET", "POST"])
@role_required("admin", "officer")
def add_member():
    """Add a society member and optionally create their member login."""
    if request.method == "GET":
        return render_template("add_member.html")

    member_number = request.form.get("member_number", "").strip()
    full_name = request.form.get("full_name", "").strip()
    national_id = request.form.get("national_id", "").strip()
    phone = request.form.get("phone", "").strip()
    email = request.form.get("email", "").strip()
    address = request.form.get("address", "").strip()
    monthly_income = safe_float(request.form.get("monthly_income"))
    savings_balance = safe_float(request.form.get("savings_balance"))
    account_age_months = safe_int(request.form.get("account_age_months"), 1)

    create_login = request.form.get("create_login") == "yes"
    login_username = request.form.get("login_username", "").strip()
    login_password = request.form.get("login_password", "")

    if not member_number or not full_name or not national_id:
        flash("Member number, name and national ID are required.", "danger")
        return render_template("add_member.html")
    if monthly_income < 0 or savings_balance < 0 or account_age_months < 0:
        flash("Income, savings and account age cannot be negative.", "danger")
        return render_template("add_member.html")
    if create_login:
        if not login_username or not login_password:
            flash("Enter a username and password, or untick Create login.", "danger")
            return render_template("add_member.html")
        if len(login_password) < 8:
            flash("The member login password must be at least 8 characters.", "danger")
            return render_template("add_member.html")

    connection = get_connection()
    try:
        duplicate_member = connection.execute(
            "SELECT member_number, national_id FROM members "
            "WHERE member_number = ? OR national_id = ? LIMIT 1",
            (member_number, national_id),
        ).fetchone()
        if duplicate_member:
            if duplicate_member["member_number"] == member_number:
                flash("That member number already exists. Use a unique member number.", "danger")
            else:
                flash("That national ID is already registered to another member.", "danger")
            return render_template("add_member.html")

        if create_login:
            existing_user = connection.execute(
                "SELECT id FROM users WHERE username = ?", (login_username,)
            ).fetchone()
            if existing_user:
                flash("That username is already taken. Choose another username.", "danger")
                return render_template("add_member.html")

        cursor = connection.execute(
            """INSERT INTO members (
                member_number, full_name, national_id, phone, email, address,
                monthly_income, savings_balance, account_age_months, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (member_number, full_name, national_id, phone, email, address,
             monthly_income, savings_balance, account_age_months, "active"),
        )
        member_id = cursor.lastrowid

        if create_login:
            # This matches the current prototype's plaintext-password login.
            # Replace with password hashing before real-world deployment.
            user_cursor = connection.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                (login_username, login_password, "member"),
            )
            connection.execute(
                "UPDATE members SET user_id = ? WHERE id = ?",
                (user_cursor.lastrowid, member_id),
            )

        connection.commit()
        if create_login:
            flash(f"Member added successfully. Login created for {login_username}.", "success")
        else:
            flash("Member added successfully. No login account was created.", "success")
    except Exception:
        connection.rollback()
        app.logger.exception("Error adding member")
        flash("Could not add the member. Check that member number, national ID and username are unique.", "danger")
    finally:
        connection.close()

    return redirect(url_for("members"))


# ============================================================
# LOAN APPLICATIONS
# ============================================================

@app.route("/loans")
@login_required
def loans():

    connection = get_connection()
    query = """
        SELECT la.*, m.member_number, m.full_name,
               fa.final_risk_score, fa.risk_level, fa.explanation
        FROM loan_applications la
        LEFT JOIN members m ON la.member_id = m.id
        LEFT JOIN fraud_assessments fa ON fa.application_id = la.id
    """
    if session.get("role") == "member":
        member = get_current_member(connection)
        if not member:
            connection.close()
            flash("Your login is not linked to a member record. Please contact the administrator.", "danger")
            return redirect(url_for("dashboard"))
        applications = connection.execute(
            query + " WHERE la.member_id = ? ORDER BY la.id DESC",
            (member["id"],)
        ).fetchall()
    elif session.get("role") in ("admin", "officer"):
        applications = connection.execute(
            query + " ORDER BY la.id DESC"
        ).fetchall()
    else:
        connection.close()
        flash("You do not have permission to view loan applications.", "danger")
        return redirect(url_for("dashboard"))

    connection.close()

    return render_template(
        "loans.html",
        applications=applications,
        loans=applications
    )


# ============================================================
# APPLY FOR LOAN
# ============================================================

@app.route(
    "/apply-loan",
    methods=["GET", "POST"]
)
@login_required
def apply_loan():

    connection = get_connection()

    if session.get("role") == "member":
        current_member = get_current_member(connection)
        members_list = [current_member] if current_member and str(current_member["status"]).lower() == "active" else []
    elif session.get("role") in ("admin", "officer"):
        members_list = connection.execute(
            """
            SELECT * FROM members
            WHERE LOWER(status) = 'active'
            ORDER BY full_name
            """
        ).fetchall()
    else:
        connection.close()
        flash("You do not have permission to apply for a loan.", "danger")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        try:

            if session.get("role") == "member":
                linked_member = get_current_member(connection)
                member_id = safe_int(linked_member["id"] if linked_member else 0)
            else:
                member_id = safe_int(request.form.get("member_id"))

            loan_type = request.form.get(
                "loan_type",
                "General Loan"
            ).strip()

            purpose = request.form.get(
                "purpose",
                ""
            ).strip()

            employment_status = request.form.get(
                "employment_status",
                ""
            ).strip()

            amount_requested = safe_float(
                request.form.get(
                    "amount_requested"
                )
            )

            tenure_months = safe_int(
                request.form.get(
                    "tenure_months"
                )
            )

            monthly_income = safe_float(
                request.form.get(
                    "monthly_income"
                )
            )

            form_existing_loans_count = safe_int(
                request.form.get(
                    "existing_loans_count"
                )
            )

            collateral_value = safe_float(
                request.form.get(
                    "collateral_value"
                )
            )

            collateral_description = request.form.get(
                "collateral_description",
                ""
            ).strip()

            if not member_id:

                flash(
                    "Please select a member.",
                    "danger"
                )

                connection.close()

                return render_template(
                    "apply_loan.html",
                    members=members_list
                )

            member = connection.execute(
                """
                SELECT *
                FROM members
                WHERE id = ?
                """,
                (member_id,)
            ).fetchone()

            if not member:

                flash(
                    "Selected member was not found.",
                    "danger"
                )

                connection.close()

                return render_template(
                    "apply_loan.html",
                    members=members_list
                )

            if amount_requested <= 0:

                flash(
                    "Loan amount must be greater than zero.",
                    "danger"
                )

                connection.close()

                return render_template(
                    "apply_loan.html",
                    members=members_list
                )

            if tenure_months <= 0:

                flash(
                    "Loan tenure must be greater than zero.",
                    "danger"
                )

                connection.close()

                return render_template(
                    "apply_loan.html",
                    members=members_list
                )

            if monthly_income <= 0:

                monthly_income = safe_float(
                    member["monthly_income"]
                )

            # Actual loans already approved for this member.
            actual_existing_loans = get_existing_loan_count(
                connection,
                member_id
            )

            risk_existing_loans_count = max(
                form_existing_loans_count,
                actual_existing_loans
            )

            # IMPORTANT:
            # Count earlier applications from the SAME member.
            duplicate_applications_count = (
                get_previous_application_count(
                    connection,
                    member_id
                )
            )

            connection.execute(
                """
                INSERT INTO loan_applications (
                    member_id,
                    loan_type,
                    amount_requested,
                    tenure_months,
                    purpose,
                    employment_status,
                    monthly_income,
                    existing_loans_count,
                    collateral_description,
                    collateral_value,
                    status,
                    eligibility_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    member_id,
                    loan_type,
                    amount_requested,
                    tenure_months,
                    purpose,
                    employment_status,
                    monthly_income,
                    risk_existing_loans_count,
                    collateral_description,
                    collateral_value,
                    "Pending",
                    "Pending"
                )
            )

            application_id = connection.execute(
                """
                SELECT last_insert_rowid()
                """
            ).fetchone()[0]

            application = connection.execute(
                """
                SELECT *
                FROM loan_applications
                WHERE id = ?
                """,
                (application_id,)
            ).fetchone()

            # ----------------------------------------------------
            # FRAUD DETECTION
            # ----------------------------------------------------

            from ml.fraud_detection import calculate_fraud_risk

            fraud_result = calculate_fraud_risk(
                application,
                member,
                existing_loans_count=(
                    risk_existing_loans_count
                ),
                account_age_months=safe_int(
                    member["account_age_months"]
                ),
                duplicate_applications_count=(
                    duplicate_applications_count
                )
            )

            fraud_result = normalize_fraud_result(
                fraud_result,
                duplicate_applications_count
            )

            # ----------------------------------------------------
            # DUPLICATE NATIONAL ID
            # ----------------------------------------------------

            duplicate_id_count = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM members
                WHERE national_id = ?
                """,
                (
                    member["national_id"],
                )
            ).fetchone()["count"]

            if duplicate_id_count > 1:

                fraud_result["duplicate_id_flag"] = 1

                fraud_result["rule_score"] = min(
                    100,
                    safe_float(
                        fraud_result["rule_score"]
                    ) + 25
                )

                fraud_result["final_risk_score"] = min(
                    100,
                    safe_float(
                        fraud_result["final_risk_score"]
                    ) + 25
                )

                if (
                    "Duplicate national ID"
                    not in fraud_result["explanation"]
                ):

                    fraud_result["explanation"] += (
                        "; Duplicate national ID"
                    )

                if (
                    fraud_result["final_risk_score"]
                    >= 70
                ):

                    fraud_result["risk_level"] = "High"

                elif (
                    fraud_result["final_risk_score"]
                    >= 40
                ):

                    fraud_result["risk_level"] = "Medium"

                else:

                    fraud_result["risk_level"] = "Low"

            insert_fraud_assessment(
                connection,
                application_id,
                fraud_result
            )

            connection.commit()
            connection.close()

            flash(
                (
                    "Loan application submitted successfully. "
                    f"Fraud risk: "
                    f"{fraud_result['risk_level']} "
                    f"({fraud_result['final_risk_score']:.1f})"
                ),
                "success"
            )

            return redirect(
                url_for("loans")
            )

        except Exception as error:

            connection.rollback()
            connection.close()

            print(
                "LOAN APPLICATION ERROR:",
                repr(error)
            )

            flash(
                f"Error submitting loan application: {error}",
                "danger"
            )

            return redirect(
                url_for("apply_loan")
            )

    connection.close()

    return render_template(
        "apply_loan.html",
        members=members_list
    )


# ============================================================
# FRAUD REVIEW
# ============================================================

@app.route("/fraud-review")
@role_required(
    "admin",
    "officer"
)
def fraud_review():

    connection = get_connection()

    # Generate assessments for older applications that
    # do not have one yet.
    applications_without_assessment = connection.execute(
        """
        SELECT
            la.*
        FROM loan_applications la
        LEFT JOIN fraud_assessments fa
            ON fa.application_id = la.id
        WHERE fa.id IS NULL
        ORDER BY la.id DESC
        """
    ).fetchall()

    from ml.fraud_detection import calculate_fraud_risk

    for application in applications_without_assessment:

        member = connection.execute(
            """
            SELECT *
            FROM members
            WHERE id = ?
            """,
            (
                application["member_id"],
            )
        ).fetchone()

        actual_existing_loans = (
            get_existing_loan_count(
                connection,
                application["member_id"]
            )
        )

        duplicate_applications_count = (
            get_previous_application_count(
                connection,
                application["member_id"],
                application["id"]
            )
        )

        fraud_result = calculate_fraud_risk(
            application,
            member,
            existing_loans_count=max(
                safe_int(
                    application[
                        "existing_loans_count"
                    ]
                ),
                actual_existing_loans
            ),
            account_age_months=safe_int(
                member["account_age_months"]
                if member
                else 0
            ),
            duplicate_applications_count=(
                duplicate_applications_count
            )
        )

        fraud_result = normalize_fraud_result(
            fraud_result,
            duplicate_applications_count
        )

        insert_fraud_assessment(
            connection,
            application["id"],
            fraud_result
        )

    connection.commit()

    assessments = connection.execute(
        """
        SELECT
            fa.*,
            la.loan_type,
            la.amount_requested,
            la.tenure_months,
            la.status AS application_status,
            m.member_number,
            m.full_name
        FROM fraud_assessments fa
        LEFT JOIN loan_applications la
            ON fa.application_id = la.id
        LEFT JOIN members m
            ON la.member_id = m.id
        ORDER BY fa.id DESC
        """
    ).fetchall()

    connection.close()

    return render_template(
        "fraud_review.html",
        assessments=assessments
    )


# ============================================================
# APPROVE LOAN
# ============================================================

@app.route(
    "/approve-loan/<int:application_id>"
)
@role_required(
    "admin",
    "officer"
)
def approve_loan(application_id):

    connection = get_connection()

    try:

        application = connection.execute(
            """
            SELECT *
            FROM loan_applications
            WHERE id = ?
            """,
            (
                application_id,
            )
        ).fetchone()

        if not application:

            connection.close()

            flash(
                "Loan application not found.",
                "danger"
            )

            return redirect(
                url_for("loans")
            )

        existing_loan = connection.execute(
            """
            SELECT *
            FROM loans
            WHERE application_id = ?
            """,
            (
                application_id,
            )
        ).fetchone()

        if existing_loan:

            connection.close()

            flash(
                "A loan has already been created for this application.",
                "danger"
            )

            return redirect(
                url_for("loans")
            )

        principal = safe_float(
            application[
                "amount_requested"
            ]
        )

        tenure_months = safe_int(
            application[
                "tenure_months"
            ]
        )

        # Current prototype interest rate.
        interest_rate = 12.0

        emi_amount = calculate_emi(
            principal,
            interest_rate,
            tenure_months
        )

        total_payable = round(
            emi_amount * tenure_months,
            2
        )

        connection.execute(
            """
            UPDATE loan_applications
            SET status = 'Approved',
                eligibility_status = 'Eligible',
                reviewed_at = CURRENT_TIMESTAMP,
                reviewed_by = ?
            WHERE id = ?
            """,
            (
                session.get("user_id"),
                application_id
            )
        )

        connection.execute(
            """
            INSERT INTO loans (
                application_id,
                member_id,
                principal_amount,
                interest_rate,
                tenure_months,
                emi_amount,
                total_payable,
                outstanding_amount,
                disbursement_date,
                status
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                CURRENT_DATE, ?
            )
            """,
            (
                application_id,
                application["member_id"],
                principal,
                interest_rate,
                tenure_months,
                emi_amount,
                total_payable,
                total_payable,
                "Active"
            )
        )

        loan_id = connection.execute(
            """
            SELECT last_insert_rowid()
            """
        ).fetchone()[0]

        # Generate the full repayment schedule.
        for installment_number in range(
            1,
            tenure_months + 1
        ):

            connection.execute(
                """
                INSERT INTO repayments (
                    loan_id,
                    installment_number,
                    due_date,
                    amount_due,
                    amount_paid,
                    status
                )
                VALUES (
                    ?,
                    ?,
                    DATE(CURRENT_DATE, ?),
                    ?,
                    0,
                    'pending'
                )
                """,
                (
                    loan_id,
                    installment_number,
                    f"+{installment_number} month",
                    emi_amount
                )
            )

        connection.commit()
        connection.close()

        flash(
            (
                f"Loan approved successfully. "
                f"Loan ID: {loan_id}, "
                f"EMI: ₹{emi_amount:,.2f}"
            ),
            "success"
        )

    except Exception as error:

        connection.rollback()
        connection.close()

        print(
            "APPROVE LOAN ERROR:",
            repr(error)
        )

        flash(
            f"Error approving loan: {error}",
            "danger"
        )

    return redirect(
        url_for("loans")
    )


# ============================================================
# REPAYMENTS
# ============================================================

@app.route("/repayments")
@login_required
def repayments():

    connection = get_connection()

    repayment_query = """
        SELECT r.*, l.principal_amount, l.outstanding_amount,
               l.emi_amount, l.status AS loan_status,
               m.member_number, m.full_name
        FROM repayments r
        LEFT JOIN loans l ON r.loan_id = l.id
        LEFT JOIN members m ON l.member_id = m.id
    """
    if session.get("role") == "member":
        member = get_current_member(connection)
        if not member:
            connection.close()
            flash("Your login is not linked to a member record. Please contact the administrator.", "danger")
            return redirect(url_for("dashboard"))
        repayments_list = connection.execute(
            repayment_query + " WHERE l.member_id = ? ORDER BY r.due_date ASC, r.id ASC",
            (member["id"],)
        ).fetchall()
    elif session.get("role") in ("admin", "officer"):
        repayments_list = connection.execute(
            repayment_query + " ORDER BY r.due_date ASC, r.id ASC"
        ).fetchall()
    else:
        connection.close()
        flash("You do not have permission to view repayments.", "danger")
        return redirect(url_for("dashboard"))

    connection.close()

    return render_template(
        "repayments.html",
        repayments=repayments_list
    )


# ============================================================
# PROCESS REPAYMENT
# ============================================================

@app.route(
    "/repayments/pay/<int:repayment_id>",
    methods=["POST"]
)
@role_required("admin", "officer")
def process_repayment(repayment_id):

    connection = get_connection()

    try:

        repayment = connection.execute(
            """
            SELECT *
            FROM repayments
            WHERE id = ?
            """,
            (
                repayment_id,
            )
        ).fetchone()

        if not repayment:

            connection.close()

            flash(
                "Repayment record not found.",
                "danger"
            )

            return redirect(
                url_for("repayments")
            )

        if (
            str(
                repayment["status"]
            ).lower()
            == "paid"
        ):

            connection.close()

            flash(
                "This installment has already been paid.",
                "danger"
            )

            return redirect(
                url_for("repayments")
            )

        amount_paid = safe_float(
            repayment["amount_due"]
        )

        connection.execute(
            """
            UPDATE repayments
            SET amount_paid = ?,
                payment_date = CURRENT_DATE,
                status = 'paid'
            WHERE id = ?
            """,
            (
                amount_paid,
                repayment_id
            )
        )

        loan = connection.execute(
            """
            SELECT *
            FROM loans
            WHERE id = ?
            """,
            (
                repayment["loan_id"],
            )
        ).fetchone()

        if loan:

            new_outstanding = max(
                0,
                safe_float(
                    loan["outstanding_amount"]
                ) - amount_paid
            )

            unpaid_count = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM repayments
                WHERE loan_id = ?
                  AND LOWER(status) != 'paid'
                """,
                (
                    repayment["loan_id"],
                )
            ).fetchone()["count"]

            if unpaid_count == 0:
                loan_status = "Completed"
            else:
                loan_status = "Active"

            connection.execute(
                """
                UPDATE loans
                SET outstanding_amount = ?,
                    status = ?
                WHERE id = ?
                """,
                (
                    round(
                        new_outstanding,
                        2
                    ),
                    loan_status,
                    repayment["loan_id"]
                )
            )

        connection.commit()
        connection.close()

        flash(
            (
                f"Payment of "
                f"₹{amount_paid:,.2f} "
                f"recorded successfully."
            ),
            "success"
        )

    except Exception as error:

        connection.rollback()
        connection.close()

        print(
            "REPAYMENT ERROR:",
            repr(error)
        )

        flash(
            f"Error processing repayment: {error}",
            "danger"
        )

    return redirect(
        url_for("repayments")
    )


# ============================================================
# LOAN DETAILS
# ============================================================

@app.route(
    "/loan/<int:loan_id>"
)
@login_required
def loan_details(loan_id):

    connection = get_connection()

    if session.get("role") == "member":
        member = get_current_member(connection)
        if not member:
            connection.close()
            flash("Your login is not linked to a member record. Please contact the administrator.", "danger")
            return redirect(url_for("dashboard"))
        loan = connection.execute(
            """
            SELECT l.*, m.member_number, m.full_name, m.phone, m.email
            FROM loans l LEFT JOIN members m ON l.member_id = m.id
            WHERE l.id = ? AND l.member_id = ?
            """,
            (loan_id, member["id"])
        ).fetchone()
    elif session.get("role") in ("admin", "officer"):
        loan = connection.execute(
            """
            SELECT l.*, m.member_number, m.full_name, m.phone, m.email
            FROM loans l LEFT JOIN members m ON l.member_id = m.id
            WHERE l.id = ?
            """,
            (loan_id,)
        ).fetchone()
    else:
        connection.close()
        flash("You do not have permission to view loan details.", "danger")
        return redirect(url_for("dashboard"))

    repayments_list = connection.execute(
        """
        SELECT *
        FROM repayments
        WHERE loan_id = ?
        ORDER BY installment_number
        """,
        (
            loan_id,
        )
    ).fetchall()

    connection.close()

    if not loan:

        flash(
            "Loan not found.",
            "danger"
        )

        return redirect(
            url_for("loans")
        )

    return render_template(
        "loan_details.html",
        loan=loan,
        repayments=repayments_list
    )


# ============================================================
# HEALTH CHECK
# ============================================================

@app.route("/health")
def health():

    return jsonify(
        {
            "status": "ok",
            "application": (
                "Cooperative Society "
                "Loan Management System"
            ),
            "timestamp": datetime.now().isoformat()
        }
    )




# ============================================================
# RUN APPLICATION
# ============================================================

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
