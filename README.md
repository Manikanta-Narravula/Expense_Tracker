# Expense Tracker

A multi-user personal finance web application built with Python, Flask, HTML, CSS, JavaScript, MySQL/SQLite and Chart.js.

## Features

- Phone-number-based registration and login (10-digit Indian mobile number)
- Secure password hashing and Flask-Login sessions
- Expense validation: a new or edited expense cannot exceed the available balance
- User-specific transactions and budgets
- Add, edit, delete, search and filter income/expense transactions
- Dashboard totals: all-time income, expenses and balance
- Weekly daily-expense bar chart (Monday–Sunday)
- Monthly bar chart for the current calendar year
- Current-month category pie chart
- Monthly category budgets with spending progress
- CSV, Excel and PDF report downloads
- Light/dark mode saved in browser localStorage
- Responsive layout for desktop and mobile
- CSRF protection on forms

## Requirements

- Python 3.10+
- MySQL 8+ (optional for local trial; SQLite is the default)
- A modern browser

## 1. Extract and open the project

Open a terminal in the `expense_tracker` folder.

## 2. Create a virtual environment

Windows:
```bash
py -m venv .venv
.venv\Scripts\activate
```

macOS/Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 3. Install packages

```bash
pip install -r requirements.txt
```

## 4. Configure the database

### Quick start with SQLite

The app uses SQLite automatically if `DATABASE_URL` is not set. No database server is needed for your first run.

### Use MySQL

Create a database:
```sql
CREATE DATABASE expense_tracker CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

Copy `.env.example` to `.env`, then set:
```env
DATABASE_URL=mysql+pymysql://YOUR_USERNAME:YOUR_PASSWORD@localhost:3306/expense_tracker?charset=utf8mb4
SECRET_KEY=put-a-long-random-secret-here
FLASK_DEBUG=1
COOKIE_SECURE=0
```

Replace the username and password with your local MySQL credentials. Avoid special URL characters in passwords unless URL-encoded.

## 5. Run the application

```bash
python app.py
```

Open http://127.0.0.1:5000

Register a new account. Each account sees only its own transactions and budgets.

## Pages

- `/register` — create an account
- `/login` — sign in
- `/dashboard` — financial overview and charts
- `/transactions` — transaction history and filters
- `/transactions/add` — add income or expense
- `/budgets` — category budgets
- `/reports` — download reports
- `/profile` — update display name

## Notes and current limitations

- The forgot-password page is a placeholder. Phone-number login does not automatically verify ownership of a number. To enable secure phone verification and password recovery, connect an SMS provider and implement expiring one-time OTP codes.
- The spending prediction, automated recurring reminders, mobile number OTP verification, and a full user profile/password-change workflow are not included in this first runnable version. They can be added in a next development phase.
- The current dashboard graphs use actual database transactions, not sample/hardcoded values.
- Currency is displayed as Indian Rupees (₹); amounts are stored as decimal values.
- For production deployment, set a strong `SECRET_KEY`, `FLASK_DEBUG=0`, `COOKIE_SECURE=1` when using HTTPS, use managed MySQL, configure backups, and run behind a production WSGI server. Do not deploy Flask's development server.

## Suggested next improvements

1. Phone-number verification and password recovery using SMS OTP.
2. Recurring transactions and reminder notifications.
3. Historical spending forecasts.
4. User password change and account deletion.
5. Automated tests and deployment configuration.


## Added business rules

- Accounts are created and accessed using a 10-digit Indian mobile number and password. Email is no longer requested on registration or login screens.
- Phone numbers are account identifiers, but SMS OTP ownership verification is not active until an SMS provider is configured.
- Available balance is total income minus total expenses. The app blocks a new or edited expense if it exceeds the available balance.
- The app also prevents editing an income transaction in a way that would make the overall balance negative.
