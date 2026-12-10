import os
import io
import csv
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps

from flask import Flask, render_template, redirect, url_for, flash, request, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func, extract, text, inspect
from sqlalchemy.exc import IntegrityError

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-this-secret-key-before-deployment")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
    "DATABASE_URL", "sqlite:///expense_tracker.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("COOKIE_SECURE", "0") == "1"

db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access your dashboard."


# ----------------------------- Database models -----------------------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    phone_number = db.Column(db.String(20), unique=True, nullable=True, index=True)
    # Legacy compatibility only; the interface no longer uses email.
    email = db.Column(db.String(150), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    transactions = db.relationship("Transaction", backref="owner", lazy=True, cascade="all, delete-orphan")
    budgets = db.relationship("Budget", backref="owner", lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)  # income / expense
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    category = db.Column(db.String(60), nullable=False)
    description = db.Column(db.String(250), default="")
    payment_method = db.Column(db.String(40), default="Other")
    transaction_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    category = db.Column(db.String(60), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ----------------------------- Helpers -------------------------------------

EXPENSE_CATEGORIES = ["Food", "Travel", "Shopping", "Education", "Bills", "Health", "Entertainment", "Other"]
INCOME_CATEGORIES = ["Salary", "Allowance", "Business", "Gift", "Other"]
PAYMENT_METHODS = ["Cash", "UPI", "Card", "Bank Transfer", "Other"]


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def user_transactions():
    return Transaction.query.filter_by(user_id=current_user.id)


def available_balance(exclude_transaction_id=None):
    query = db.session.query(Transaction.kind, func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id
    )
    if exclude_transaction_id is not None:
        query = query.filter(Transaction.id != exclude_transaction_id)
    totals = {kind: Decimal(str(total or 0)) for kind, total in query.group_by(Transaction.kind).all()}
    return totals.get("income", Decimal("0")) - totals.get("expense", Decimal("0"))


def month_bounds(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return start, end


def parse_amount(value):
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount <= 0 or amount > Decimal("9999999999"):
            raise ValueError
        return amount.quantize(Decimal("0.01"))
    except Exception:
        raise ValueError("Enter a valid amount greater than zero.")


def owned_transaction(transaction_id):
    item = Transaction.query.filter_by(id=transaction_id, user_id=current_user.id).first_or_404()
    return item


# ----------------------------- Authentication -----------------------------

@app.route("/")
def home():
    return redirect(url_for("dashboard") if current_user.is_authenticated else url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone_number = request.form.get("phone_number", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not full_name or len(full_name) > 100:
            flash("Enter your name (maximum 100 characters).", "danger")
        elif not phone_number.isdigit() or len(phone_number) != 10:
            flash("Enter a valid 10-digit Indian mobile number.", "danger")
        elif User.query.filter_by(phone_number=phone_number).first():
            flash("An account with this phone number already exists.", "danger")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        elif password != confirm:
            flash("Passwords do not match.", "danger")
        else:
            # Internal legacy value keeps older SQLite schemas compatible.
            user = User(full_name=full_name, phone_number=phone_number, email=f"{phone_number}@phone.local")
            user.set_password(password)
            db.session.add(user)
            try:
                db.session.commit()
                login_user(user)
                flash("Your account has been created.", "success")
                return redirect(url_for("dashboard"))
            except IntegrityError:
                db.session.rollback()
                flash("An account with this phone number already exists.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        phone_number = request.form.get("phone_number", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(phone_number=phone_number).first()
        if user and user.check_password(password):
            login_user(user, remember=bool(request.form.get("remember")))
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("Incorrect phone number or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    # Phone-based password recovery requires an SMS/OTP provider.
    if request.method == "POST":
        flash("Phone OTP password recovery is not configured yet. Contact the app administrator.", "info")
        return redirect(url_for("login"))
    return render_template("forgot_password.html")


# ----------------------------- Dashboard -----------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=7)
    month_start, month_end = month_bounds(today.year, today.month)

    total_income = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "income"
    ).scalar()
    total_expense = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "expense"
    ).scalar()
    month_income = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "income",
        Transaction.transaction_date >= month_start, Transaction.transaction_date < month_end
    ).scalar()
    month_expense = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "expense",
        Transaction.transaction_date >= month_start, Transaction.transaction_date < month_end
    ).scalar()
    week_expense = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "expense",
        Transaction.transaction_date >= week_start, Transaction.transaction_date < week_end
    ).scalar()

    recent = user_transactions().order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).limit(6).all()

    # Current week: Monday through Sunday.
    weekly_labels, weekly_values = [], []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        value = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
            Transaction.user_id == current_user.id, Transaction.kind == "expense",
            Transaction.transaction_date == day
        ).scalar()
        weekly_labels.append(day.strftime("%a"))
        weekly_values.append(float(value))

    # Current calendar year, grouped by month.
    monthly_labels, monthly_values = [], []
    for month in range(1, 13):
        value = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
            Transaction.user_id == current_user.id, Transaction.kind == "expense",
            extract("year", Transaction.transaction_date) == today.year,
            extract("month", Transaction.transaction_date) == month
        ).scalar()
        monthly_labels.append(date(today.year, month, 1).strftime("%b"))
        monthly_values.append(float(value))

    category_rows = db.session.query(
        Transaction.category, func.sum(Transaction.amount)
    ).filter(
        Transaction.user_id == current_user.id, Transaction.kind == "expense",
        Transaction.transaction_date >= month_start, Transaction.transaction_date < month_end
    ).group_by(Transaction.category).all()

    budget_total = db.session.query(func.coalesce(func.sum(Budget.amount), 0)).filter_by(
        user_id=current_user.id, month=today.month, year=today.year
    ).scalar()

    return render_template(
        "dashboard.html", total_income=money(total_income), total_expense=money(total_expense),
        balance=money(Decimal(str(total_income)) - Decimal(str(total_expense))),
        month_income=money(month_income), month_expense=money(month_expense),
        week_expense=money(week_expense), recent=recent,
        weekly_labels=weekly_labels, weekly_values=weekly_values,
        monthly_labels=monthly_labels, monthly_values=monthly_values,
        category_labels=[r[0] for r in category_rows],
        category_values=[float(r[1]) for r in category_rows],
        budget_total=money(budget_total), year=today.year
    )


# ----------------------------- Transactions --------------------------------

@app.route("/transactions")
@login_required
def transactions():
    query = user_transactions()
    kind = request.args.get("kind", "")
    category = request.args.get("category", "")
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    search = request.args.get("q", "").strip()
    if kind in ("income", "expense"):
        query = query.filter_by(kind=kind)
    if category:
        query = query.filter_by(category=category)
    if start:
        try:
            query = query.filter(Transaction.transaction_date >= date.fromisoformat(start))
        except ValueError:
            flash("Invalid start date filter.", "warning")
    if end:
        try:
            query = query.filter(Transaction.transaction_date <= date.fromisoformat(end))
        except ValueError:
            flash("Invalid end date filter.", "warning")
    if search:
        query = query.filter(Transaction.description.ilike(f"%{search}%"))
    items = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).all()
    return render_template("transactions.html", items=items, categories=sorted(set(EXPENSE_CATEGORIES + INCOME_CATEGORIES)))


@app.route("/transactions/add", methods=["GET", "POST"])
@login_required
def add_transaction():
    if request.method == "POST":
        try:
            kind = request.form.get("kind", "expense")
            if kind not in ("income", "expense"):
                raise ValueError("Choose income or expense.")
            category = request.form.get("category", "").strip()
            allowed = INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
            if category not in allowed:
                raise ValueError("Choose a valid category.")
            amount = parse_amount(request.form.get("amount", ""))
            if kind == "expense":
                balance = available_balance()
                if amount > balance:
                    raise ValueError(f"Expense cannot exceed your available balance of ₹{balance:.2f}.")
            transaction_date = date.fromisoformat(request.form.get("transaction_date", ""))
            description = request.form.get("description", "").strip()[:250]
            payment_method = request.form.get("payment_method", "Other")
            if payment_method not in PAYMENT_METHODS:
                payment_method = "Other"
            item = Transaction(user_id=current_user.id, kind=kind, amount=amount,
                               category=category, description=description,
                               payment_method=payment_method, transaction_date=transaction_date)
            db.session.add(item)
            db.session.commit()
            flash("Transaction added successfully.", "success")
            return redirect(url_for("transactions"))
        except ValueError as error:
            flash(str(error), "danger")
    return render_template("transaction_form.html", item=None, today=date.today().isoformat(),
                           expense_categories=EXPENSE_CATEGORIES, income_categories=INCOME_CATEGORIES,
                           payment_methods=PAYMENT_METHODS)


@app.route("/transactions/<int:transaction_id>/edit", methods=["GET", "POST"])
@login_required
def edit_transaction(transaction_id):
    item = owned_transaction(transaction_id)
    if request.method == "POST":
        try:
            kind = request.form.get("kind", "expense")
            if kind not in ("income", "expense"):
                raise ValueError("Choose income or expense.")
            category = request.form.get("category", "").strip()
            allowed = INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
            if category not in allowed:
                raise ValueError("Choose a valid category.")
            amount = parse_amount(request.form.get("amount", ""))
            balance_without_item = available_balance(exclude_transaction_id=item.id)
            if kind == "expense" and amount > balance_without_item:
                raise ValueError(f"Expense cannot exceed your available balance of ₹{balance_without_item:.2f}.")
            if kind == "income" and balance_without_item + amount < 0:
                raise ValueError("This change would make your balance negative. Reduce expenses or increase income first.")
            item.kind = kind
            item.category = category
            item.amount = amount
            item.transaction_date = date.fromisoformat(request.form.get("transaction_date", ""))
            item.description = request.form.get("description", "").strip()[:250]
            payment = request.form.get("payment_method", "Other")
            item.payment_method = payment if payment in PAYMENT_METHODS else "Other"
            db.session.commit()
            flash("Transaction updated.", "success")
            return redirect(url_for("transactions"))
        except ValueError as error:
            flash(str(error), "danger")
    return render_template("transaction_form.html", item=item, today=date.today().isoformat(),
                           expense_categories=EXPENSE_CATEGORIES, income_categories=INCOME_CATEGORIES,
                           payment_methods=PAYMENT_METHODS)


@app.route("/transactions/<int:transaction_id>/delete", methods=["POST"])
@login_required
def delete_transaction(transaction_id):
    item = owned_transaction(transaction_id)
    db.session.delete(item)
    db.session.commit()
    flash("Transaction deleted.", "success")
    return redirect(url_for("transactions"))


# ----------------------------- Budgets -------------------------------------

@app.route("/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    today = date.today()
    if request.method == "POST":
        try:
            category = request.form.get("category", "")
            if category not in EXPENSE_CATEGORIES:
                raise ValueError("Choose a valid expense category.")
            amount = parse_amount(request.form.get("amount", ""))
            month = int(request.form.get("month", today.month))
            year = int(request.form.get("year", today.year))
            if month < 1 or month > 12 or year < 2000 or year > 2100:
                raise ValueError("Enter a valid budget month and year.")
            budget = Budget.query.filter_by(user_id=current_user.id, category=category, month=month, year=year).first()
            if budget:
                budget.amount = amount
            else:
                db.session.add(Budget(user_id=current_user.id, category=category, amount=amount, month=month, year=year))
            db.session.commit()
            flash("Budget saved.", "success")
            return redirect(url_for("budgets"))
        except (ValueError, TypeError):
            flash("Enter a valid category, amount, month and year.", "danger")

    rows = Budget.query.filter_by(user_id=current_user.id).order_by(Budget.year.desc(), Budget.month.desc()).all()
    current_budgets = Budget.query.filter_by(user_id=current_user.id, month=today.month, year=today.year).all()
    usage = {}
    for budget in current_budgets:
        spent = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
            Transaction.user_id == current_user.id, Transaction.kind == "expense",
            Transaction.category == budget.category,
            extract("month", Transaction.transaction_date) == today.month,
            extract("year", Transaction.transaction_date) == today.year
        ).scalar()
        usage[budget.id] = money(spent)
    return render_template("budgets.html", rows=rows, usage=usage, today=today,
                           expense_categories=EXPENSE_CATEGORIES)


@app.route("/budgets/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete_budget(budget_id):
    budget = Budget.query.filter_by(id=budget_id, user_id=current_user.id).first_or_404()
    db.session.delete(budget)
    db.session.commit()
    flash("Budget deleted.", "success")
    return redirect(url_for("budgets"))


# ----------------------------- Reports / exports --------------------------

@app.route("/reports")
@login_required
def reports():
    return render_template("reports.html")


@app.route("/reports/csv")
@login_required
def export_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Type", "Category", "Amount (INR)", "Payment method", "Description"])
    for item in user_transactions().order_by(Transaction.transaction_date.desc()).all():
        writer.writerow([item.transaction_date.isoformat(), item.kind, item.category,
                         str(item.amount), item.payment_method, item.description])
    data = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    data.seek(0)
    return send_file(data, mimetype="text/csv", as_attachment=True, download_name="expense-report.csv")


@app.route("/reports/excel")
@login_required
def export_excel():
    try:
        from openpyxl import Workbook
    except ImportError:
        flash("Excel export requires openpyxl. Install requirements.txt.", "danger")
        return redirect(url_for("reports"))
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Transactions"
    sheet.append(["Date", "Type", "Category", "Amount (INR)", "Payment method", "Description"])
    for item in user_transactions().order_by(Transaction.transaction_date.desc()).all():
        sheet.append([item.transaction_date.isoformat(), item.kind, item.category,
                      float(item.amount), item.payment_method, item.description])
    for cell in sheet[1]:
        cell.font = cell.font.copy(bold=True)
    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return send_file(stream, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True, download_name="expense-report.xlsx")


@app.route("/reports/pdf")
@login_required
def export_pdf():
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError:
        flash("PDF export requires reportlab. Install requirements.txt.", "danger")
        return redirect(url_for("reports"))
    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4)
    styles = getSampleStyleSheet()
    data = [["Date", "Type", "Category", "Amount (INR)", "Payment", "Description"]]
    for item in user_transactions().order_by(Transaction.transaction_date.desc()).all():
        data.append([item.transaction_date.isoformat(), item.kind, item.category,
                     str(item.amount), item.payment_method, (item.description or "")[:35]])
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
    ]))
    doc.build([Paragraph("Expense Tracker Report", styles["Title"]), Spacer(1, 12), table])
    stream.seek(0)
    return send_file(stream, mimetype="application/pdf", as_attachment=True, download_name="expense-report.pdf")


# ----------------------------- Profile -------------------------------------

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        if not full_name or len(full_name) > 100:
            flash("Enter a valid name.", "danger")
        else:
            current_user.full_name = full_name
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("profile"))
    return render_template("profile.html")


# ----------------------------- App startup ---------------------------------

@app.context_processor
def inject_globals():
    return {"current_year": date.today().year}


with app.app_context():
    db.create_all()
    # Upgrade an existing SQLite database by adding the phone identifier column.
    if db.engine.dialect.name == "sqlite":
        columns = {column["name"] for column in inspect(db.engine).get_columns("user")}
        if "phone_number" not in columns:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE user ADD COLUMN phone_number VARCHAR(20)"))
                connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_user_phone_number ON user (phone_number)"))


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "1") == "1")
