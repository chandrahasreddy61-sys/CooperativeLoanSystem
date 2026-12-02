import sqlite3
from pathlib import Path

# ---------------------------------------------------------
# DATABASE CONFIGURATION
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_FILE = DATABASE_DIR / "cooperative_loan.db"

DATABASE_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------
# DATABASE CONNECTION
# ---------------------------------------------------------

def get_connection():
    """Create and return a SQLite database connection."""
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# ---------------------------------------------------------
# DATABASE INITIALIZATION
# ---------------------------------------------------------

def initialize_database():

    connection = get_connection()
    cursor = connection.cursor()

    # -----------------------------------------------------
    # USERS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK (
                role IN ('admin', 'officer', 'member')
            ),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # -----------------------------------------------------
    # MEMBERS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            member_number TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            national_id TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            email TEXT,
            address TEXT,
            monthly_income REAL DEFAULT 0,
            savings_balance REAL DEFAULT 0,
            account_age_months INTEGER DEFAULT 0,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (user_id)
                REFERENCES users(id)
                ON DELETE SET NULL
        )
    """)

    # -----------------------------------------------------
    # LOAN APPLICATIONS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS loan_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            member_id INTEGER NOT NULL,

            loan_type TEXT NOT NULL,
            amount_requested REAL NOT NULL,
            tenure_months INTEGER NOT NULL,
            purpose TEXT,

            employment_status TEXT,
            monthly_income REAL NOT NULL,
            existing_loans_count INTEGER DEFAULT 0,

            collateral_description TEXT,
            collateral_value REAL DEFAULT 0,

            status TEXT DEFAULT 'pending',

            eligibility_status TEXT DEFAULT 'pending',

            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,

            reviewed_by INTEGER,

            FOREIGN KEY (member_id)
                REFERENCES members(id)
                ON DELETE CASCADE,

            FOREIGN KEY (reviewed_by)
                REFERENCES users(id)
                ON DELETE SET NULL
        )
    """)

    # -----------------------------------------------------
    # FRAUD ASSESSMENTS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fraud_assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            application_id INTEGER NOT NULL UNIQUE,

            rule_score REAL DEFAULT 0,
            ml_score REAL DEFAULT 0,
            final_risk_score REAL DEFAULT 0,

            risk_level TEXT DEFAULT 'low',

            duplicate_id_flag INTEGER DEFAULT 0,
            high_loan_ratio_flag INTEGER DEFAULT 0,
            new_account_flag INTEGER DEFAULT 0,
            multiple_loans_flag INTEGER DEFAULT 0,
            suspicious_transaction_flag INTEGER DEFAULT 0,

            explanation TEXT,

            reviewed_by INTEGER,
            review_status TEXT DEFAULT 'pending',
            review_comments TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,

            FOREIGN KEY (application_id)
                REFERENCES loan_applications(id)
                ON DELETE CASCADE,

            FOREIGN KEY (reviewed_by)
                REFERENCES users(id)
                ON DELETE SET NULL
        )
    """)

    # -----------------------------------------------------
    # LOANS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            application_id INTEGER NOT NULL UNIQUE,
            member_id INTEGER NOT NULL,

            principal_amount REAL NOT NULL,
            interest_rate REAL NOT NULL,
            tenure_months INTEGER NOT NULL,

            emi_amount REAL DEFAULT 0,
            total_payable REAL DEFAULT 0,
            outstanding_amount REAL DEFAULT 0,

            disbursement_date DATE,

            status TEXT DEFAULT 'approved',

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (application_id)
                REFERENCES loan_applications(id)
                ON DELETE CASCADE,

            FOREIGN KEY (member_id)
                REFERENCES members(id)
                ON DELETE CASCADE
        )
    """)

    # -----------------------------------------------------
    # REPAYMENTS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS repayments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            loan_id INTEGER NOT NULL,

            installment_number INTEGER NOT NULL,
            due_date DATE NOT NULL,

            amount_due REAL NOT NULL,
            amount_paid REAL DEFAULT 0,

            payment_date DATE,

            status TEXT DEFAULT 'pending',

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (loan_id)
                REFERENCES loans(id)
                ON DELETE CASCADE
        )
    """)

    # -----------------------------------------------------
    # AUDIT LOGS
    # -----------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER,

            action TEXT NOT NULL,
            entity_type TEXT,
            entity_id INTEGER,

            description TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (user_id)
                REFERENCES users(id)
                ON DELETE SET NULL
        )
    """)

    # -----------------------------------------------------
    # DEFAULT ADMIN / OFFICER / MEMBER ACCOUNTS
    # -----------------------------------------------------

    cursor.execute("""
        INSERT OR IGNORE INTO users
        (username, password, role)
        VALUES (?, ?, ?)
    """, ("admin", "admin123", "admin"))

    cursor.execute("""
        INSERT OR IGNORE INTO users
        (username, password, role)
        VALUES (?, ?, ?)
    """, ("officer", "officer123", "officer"))

    connection.commit()
    connection.close()

    print("Database initialized successfully.")
    print(f"Database location: {DATABASE_FILE}")


# ---------------------------------------------------------
# RUN DIRECTLY
# ---------------------------------------------------------

if __name__ == "__main__":
    initialize_database()