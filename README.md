# Cooperative Society Loan Management System with Fraud Detection

A web-based loan management system designed for cooperative societies, with integrated fraud detection using rule-based validation and machine learning.

## Project Overview

The system helps cooperative societies manage members, loan applications, loan approvals and repayments. It also identifies potentially suspicious loan applications using a hybrid fraud detection approach.

Applications flagged as suspicious are sent for senior officer review rather than being automatically rejected.

## Key Features

- User authentication and role-based access.
- Member registration and management.
- Loan application and approval management.
- EMI calculation and repayment tracking.
- Rule-based fraud detection.
- Machine learning-based fraud risk scoring.
- Fraud review dashboard for authorized officers.
- SQLite database integration.

## Fraud Detection Methodology

The project uses a hybrid approach:

**1. Rule-Based Detection**
- Duplicate identity checks.
- Multiple loan application checks.
- High loan-to-income ratio checks.
- New account and high-value loan checks.

**2. Machine Learning Detection**
- Random Forest classification model.
- Fraud risk scoring.
- Model evaluation using classification metrics.

**Important:** A fraud risk flag indicates a potentially suspicious application. It does not prove that fraud has occurred.

## Technologies Used

| Component | Technology |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| Machine Learning | Scikit-learn |
| Algorithm | Random Forest |
| Data Processing | Pandas, NumPy |

## Project Structure

```text
CooperativeLoanSystem/
│
├── app.py
├── database.py
├── models.py
├── requirements.txt
├── train_model.py
│
├── ml/
│   └── fraud_detection.py
│
├── templates/
│
├── static/
│   ├── css/
│   └── js/
│
├── data/
├── database/
├── docs/
└── README.md
```

## Installation and Execution

### 1. Clone the repository

```bash
git clone https://github.com/chandrahasreddy61-sys/CooperativeLoanSystem.git
```

### 2. Open the project folder

```bash
cd CooperativeLoanSystem
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Initialize the database

Follow the database initialization instructions in the project source code. If your setup uses `database.py` for initialization, run:

```bash
python3 database.py
```

### 5. Run the application

```bash
python3 app.py
```

### 6. Open in your browser

```text
http://127.0.0.1:5000
```

## Project Objective

To develop a cooperative society loan management system that combines conventional loan processing with intelligent fraud risk identification, helping officers make informed lending decisions.

## Future Enhancements

- Integration with larger real-world datasets.
- Improved machine learning model performance.
- Advanced fraud analytics and reporting.
- Email and SMS notifications.
- Enhanced security and password hashing.

## Disclaimer

This project is developed for academic purposes. Fraud detection results are risk indicators and should be reviewed by authorized personnel before making loan decisions.

## Repository

[GitHub – CooperativeLoanSystem](https://github.com/chandrahasreddy61-sys/CooperativeLoanSystem)