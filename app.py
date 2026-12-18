from flask import Flask, jsonify, request, send_from_directory, session
from flask_cors import CORS
from datetime import date
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
import smtplib
from email.message import EmailMessage

# --------------------------------------------------
# FLASK APPLICATION CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)
app.secret_key = os.environ.get("BUILDPRO_SECRET_KEY", "change-this-secret-before-deployment")
CORS(app, supports_credentials=True)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "buildpro.db")

def get_db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'Staff'
        );
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT UNIQUE NOT NULL,
            amount REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
            description TEXT NOT NULL, amount REAL NOT NULL,
            expense_date TEXT NOT NULL, created_by TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS supplier_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, supplier_id INTEGER NOT NULL,
            user_email TEXT NOT NULL, rating INTEGER NOT NULL, review TEXT,
            created_at TEXT NOT NULL, UNIQUE(supplier_id, user_email)
        );
        CREATE TABLE IF NOT EXISTS purchase_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, material TEXT NOT NULL,
            supplier TEXT NOT NULL, quantity REAL NOT NULL, estimated_cost REAL NOT NULL,
            project TEXT NOT NULL, requested_by TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL, reviewed_by TEXT, review_note TEXT
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            notification_type TEXT NOT NULL DEFAULT 'general',
            is_read INTEGER NOT NULL DEFAULT 0,
            dedupe_key TEXT UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
        # Demo administrator. Change this password after first login.
        admin = db.execute("SELECT id FROM users WHERE email=?", ("admin@buildpro.com",)).fetchone()
        if not admin:
            db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                       ("BuildPro Admin", "admin@buildpro.com", generate_password_hash("Admin@123"), "Admin"))



def create_notification(user_email, title, message, notification_type="general", dedupe_key=None):
    """Save an in-app notification for one user."""
    with get_db() as db:
        db.execute(
            """INSERT OR IGNORE INTO notifications
               (user_email, title, message, notification_type, dedupe_key)
               VALUES (?, ?, ?, ?, ?)""",
            (user_email, title, message, notification_type, dedupe_key)
        )


def send_email_notification(recipient, subject, body):
    """Send email only when SMTP settings are configured; never block app actions."""
    mail_username = os.environ.get("MAIL_USERNAME")
    mail_password = os.environ.get("MAIL_PASSWORD")
    mail_sender = os.environ.get("MAIL_DEFAULT_SENDER", mail_username)

    if not mail_username or not mail_password or not recipient:
        app.logger.info("Email skipped: SMTP credentials or recipient are not configured.")
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = mail_sender
    message["To"] = recipient
    message.set_content(body)

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(mail_username, mail_password)
            server.send_message(message)
        return True
    except Exception:
        app.logger.exception("Email notification could not be sent.")
        return False


def create_low_stock_notifications(user_email):
    """Create one notification per low-stock material and stock level."""
    for material in materials:
        if material["stock"] <= material["minimum"]:
            key = f"low-stock:{user_email}:{material['id']}:{material['stock']}"
            create_notification(
                user_email,
                "Low stock alert",
                f"{material['name']} is low in stock. Available: {material['stock']} {material['unit']}; minimum required: {material['minimum']} {material['unit']}.",
                "low_stock",
                key
            )


init_db()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "Please log in first"}), 401
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "Please log in first"}), 401
        if session.get("role") != "Admin":
            return jsonify({"error": "Admin permission required"}), 403
        return fn(*args, **kwargs)
    return wrapper

@app.before_request
def protect_api():
    if request.path.startswith("/api/") and request.path not in ("/api/login", "/api/register", "/api/me", "/api/logout"):
        if not session.get("user_id"):
            return jsonify({"error": "Please log in first"}), 401

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------
# SAMPLE MATERIAL DATA
# --------------------------------------------------

materials = [
    {
        "id": 1,
        "name": "Cement",
        "category": "Building Material",
        "unit": "Bags",
        "stock": 100,
        "minimum": 50,
        "price": 380
    },
    {
        "id": 2,
        "name": "Steel Rods",
        "category": "Structural Material",
        "unit": "Kg",
        "stock": 250,
        "minimum": 100,
        "price": 65
    },
    {
        "id": 3,
        "name": "Sand",
        "category": "Raw Material",
        "unit": "Tons",
        "stock": 20,
        "minimum": 30,
        "price": 1800
    },
    {
        "id": 4,
        "name": "Bricks",
        "category": "Building Material",
        "unit": "Pieces",
        "stock": 5000,
        "minimum": 2000,
        "price": 9
    },
    {
        "id": 5,
        "name": "Gravel",
        "category": "Raw Material",
        "unit": "Tons",
        "stock": 15,
        "minimum": 25,
        "price": 1200
    }
]


# --------------------------------------------------
# SAMPLE SUPPLIER DATA
# --------------------------------------------------

suppliers = [
    {
        "id": 1,
        "name": "ABC Building Supplies",
        "phone": "9876543210",
        "material": "Cement",
        "price": 375,
        "delivery": 3
    },
    {
        "id": 2,
        "name": "XYZ Construction Traders",
        "phone": "9876543211",
        "material": "Cement",
        "price": 380,
        "delivery": 2
    },
    {
        "id": 3,
        "name": "National Steel Suppliers",
        "phone": "9876543212",
        "material": "Steel Rods",
        "price": 62,
        "delivery": 4
    },
    {
        "id": 4,
        "name": "City Sand Suppliers",
        "phone": "9876543213",
        "material": "Sand",
        "price": 1750,
        "delivery": 2
    }
]


# --------------------------------------------------
# SAMPLE ORDER DATA
# --------------------------------------------------

orders = [
    {
        "id": 101,
        "material": "Cement",
        "supplier": "ABC Building Supplies",
        "quantity": 100,
        "date": "2026-11-10",
        "status": "Delivered",
        "received": True
    },
    {
        "id": 102,
        "material": "Steel Rods",
        "supplier": "National Steel Suppliers",
        "quantity": 200,
        "date": "2026-11-12",
        "status": "Pending",
        "received": False
    }
]


# --------------------------------------------------
# INVENTORY AND DEMAND DATA
# --------------------------------------------------

physical_stock = {
    "Cement": 95,
    "Steel Rods": 250,
    "Sand": 18,
    "Bricks": 5000,
    "Gravel": 15
}

demand_records = []


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def get_next_id(records):
    """Generate the next available ID."""
    if not records:
        return 1

    return max(record["id"] for record in records) + 1


def find_material(material_id):
    """Find a material using its ID."""
    return next(
        (material for material in materials
         if material["id"] == material_id),
        None
    )


def find_supplier(supplier_id):
    """Find a supplier using its ID."""
    return next(
        (supplier for supplier in suppliers
         if supplier["id"] == supplier_id),
        None
    )


def get_request_data():
    """Safely read JSON request data."""
    return request.get_json(silent=True) or {}


def get_material_name(data):
    """Accept either a material name or material ID."""
    material_id = data.get("material_id")

    if material_id is not None:
        try:
            material = find_material(int(material_id))
            return material["name"] if material else None
        except (ValueError, TypeError):
            return None

    name = data.get("material")

    if name is None:
        return None

    name = str(name).strip()

    for material in materials:
        if material["name"].lower() == name.lower():
            return material["name"]

    return None


def get_supplier_name(data):
    """Accept either a supplier name or supplier ID."""
    supplier_id = data.get("supplier_id")

    if supplier_id is not None:
        try:
            supplier = find_supplier(int(supplier_id))
            return supplier["name"] if supplier else None
        except (ValueError, TypeError):
            return None

    name = data.get("supplier")

    if name is None:
        return None

    name = str(name).strip()

    for supplier in suppliers:
        if supplier["name"].lower() == name.lower():
            return supplier["name"]

    return None


# --------------------------------------------------
# FRONTEND ROUTES
# --------------------------------------------------

@app.route("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/css/<path:filename>")
def serve_css(filename):
    return send_from_directory(
        os.path.join(BASE_DIR, "css"),
        filename
    )


@app.route("/js/<path:filename>")
def serve_js(filename):
    return send_from_directory(
        os.path.join(BASE_DIR, "js"),
        filename
    )


# --------------------------------------------------
# LOGIN / REGISTRATION
# --------------------------------------------------

@app.route("/api/register", methods=["POST"])
def register_user():
    data = get_request_data()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if not name or not email or len(password) < 8:
        return jsonify({"error": "Name, valid email and password (at least 8 characters) are required"}), 400
    try:
        with get_db() as db:
            db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                       (name, email, generate_password_hash(password), "Staff"))
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this email already exists"}), 409
    return jsonify({"message": "Account created. You can now log in."}), 201

@app.route("/api/login", methods=["POST"])
def login_user():
    data = get_request_data()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    with get_db() as db:
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Incorrect email or password"}), 401
    session.clear()
    session.update(user_id=user["id"], name=user["name"], email=user["email"], role=user["role"])
    return jsonify({"name": user["name"], "email": user["email"], "role": user["role"]})

@app.route("/api/me")
def current_user():
    if not session.get("user_id"):
        return jsonify({"logged_in": False}), 401
    return jsonify({"logged_in": True, "name": session["name"], "email": session["email"], "role": session["role"]})

@app.route("/api/logout", methods=["POST"])
def logout_user():
    session.clear()
    return jsonify({"message": "Logged out"})

# --------------------------------------------------
# BUDGET AND EXPENSE TRACKING
# --------------------------------------------------

@app.route("/api/budgets", methods=["GET", "POST"])
def budgets_api():
    if request.method == "POST":
        if session.get("role") != "Admin":
            return jsonify({"error": "Admin permission required"}), 403
        data = get_request_data(); project = str(data.get("project", "")).strip()
        try: amount = float(data.get("amount", 0))
        except (ValueError, TypeError): return jsonify({"error": "Budget must be a number"}), 400
        if not project or amount <= 0: return jsonify({"error": "Project and positive budget are required"}), 400
        with get_db() as db:
            db.execute("INSERT INTO budgets(project,amount) VALUES(?,?) ON CONFLICT(project) DO UPDATE SET amount=excluded.amount", (project, amount))
        return jsonify({"message": "Budget saved"}), 201
    with get_db() as db:
        rows = db.execute("SELECT project, amount FROM budgets ORDER BY project").fetchall()
        expenses = db.execute("SELECT project, COALESCE(SUM(amount),0) total FROM expenses GROUP BY project").fetchall()
    spent = {r["project"]: r["total"] for r in expenses}
    return jsonify([{"project": r["project"], "budget": r["amount"], "spent": spent.get(r["project"], 0), "remaining": r["amount"]-spent.get(r["project"], 0)} for r in rows])

@app.route("/api/expenses", methods=["GET", "POST"])
def expenses_api():
    if request.method == "POST":
        if session.get("role") != "Admin":
            return jsonify({"error": "Admin permission required"}), 403
        data = get_request_data(); project = str(data.get("project", "")).strip(); description = str(data.get("description", "")).strip()
        try: amount = float(data.get("amount", 0))
        except (ValueError, TypeError): return jsonify({"error": "Expense must be a number"}), 400
        if not project or not description or amount <= 0: return jsonify({"error": "Project, description and positive amount are required"}), 400
        with get_db() as db:
            db.execute("INSERT INTO expenses(project,description,amount,expense_date,created_by) VALUES(?,?,?,?,?)", (project, description, amount, str(data.get("date") or date.today().isoformat()), session["email"]))
        return jsonify({"message": "Expense recorded"}), 201
    with get_db() as db:
        rows = db.execute("SELECT * FROM expenses ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])

# --------------------------------------------------
# SUPPLIER RATINGS
# --------------------------------------------------

@app.route("/api/suppliers/ratings", methods=["GET"])
def get_supplier_ratings():
    with get_db() as db:
        rows = db.execute("SELECT supplier_id, ROUND(AVG(rating),1) average, COUNT(*) count FROM supplier_ratings GROUP BY supplier_id").fetchall()
        reviews = db.execute("SELECT * FROM supplier_ratings ORDER BY id DESC").fetchall()
    return jsonify({"summary": [dict(r) for r in rows], "reviews": [dict(r) for r in reviews]})

@app.route("/api/suppliers/<int:supplier_id>/ratings", methods=["POST"])
def rate_supplier(supplier_id):
    if not find_supplier(supplier_id): return jsonify({"error": "Supplier not found"}), 404
    data = get_request_data()
    try: rating = int(data.get("rating", 0))
    except (ValueError, TypeError): return jsonify({"error": "Rating must be 1 to 5"}), 400
    if rating < 1 or rating > 5: return jsonify({"error": "Rating must be between 1 and 5"}), 400
    review = str(data.get("review", "")).strip()
    with get_db() as db:
        db.execute("INSERT INTO supplier_ratings(supplier_id,user_email,rating,review,created_at) VALUES(?,?,?,?,?) ON CONFLICT(supplier_id,user_email) DO UPDATE SET rating=excluded.rating, review=excluded.review, created_at=excluded.created_at", (supplier_id, session["email"], rating, review, date.today().isoformat()))
    return jsonify({"message": "Supplier rating saved"}), 201

# --------------------------------------------------
# PURCHASE REQUEST APPROVAL
# --------------------------------------------------

@app.route("/api/purchase-requests", methods=["GET", "POST"])
def purchase_requests_api():
    if request.method == "POST":
        # Staff-only operation: Admins review requests but cannot submit them.
        # The notification code below is intentionally left unchanged.
        if session.get("role") == "Admin":
            return jsonify({"error": "Administrators cannot submit staff purchase requests."}), 403
        data = get_request_data(); material_name = get_material_name(data); supplier_name = get_supplier_name(data); project = str(data.get("project", "")).strip()
        try: quantity = float(data.get("quantity", 0))
        except (ValueError, TypeError): return jsonify({"error": "Quantity must be a number"}), 400
        supplier = next((x for x in suppliers if x["name"] == supplier_name), None)
        material = next((x for x in materials if x["name"] == material_name), None)
        if not material or not supplier or supplier["material"] != material_name or quantity <= 0 or not project:
            return jsonify({"error": "Select a valid project, material, supplier and quantity"}), 400
        cost = quantity * supplier["price"]
        with get_db() as db:
            cur = db.execute(
                "INSERT INTO purchase_requests(material,supplier,quantity,estimated_cost,project,requested_by,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (material_name, supplier_name, quantity, cost, project, session["email"], "Pending", date.today().isoformat())
            )
            request_id = cur.lastrowid

        # Notify every Admin user about the newly submitted purchase request.
        with get_db() as db:
            admins = db.execute(
                "SELECT email FROM users WHERE role = ?",
                ("Admin",)
            ).fetchall()

        staff_name = session.get("name", session["email"])
        admin_message = (
            f"{staff_name} has submitted a purchase request for "
            f"{quantity:g} {material_name} from {supplier_name}. "
            f"Project: {project}. Request ID: #{request_id}."
        )

        for admin in admins:
            create_notification(
                admin["email"],
                "New Purchase Request",
                admin_message,
                "purchase_request"
            )

        return jsonify({"message": "Purchase request submitted for approval", "id": request_id}), 201
    with get_db() as db:
        rows = db.execute("SELECT * FROM purchase_requests ORDER BY id DESC").fetchall()
    all_rows = [dict(r) for r in rows]
    if session.get("role") != "Admin": all_rows = [r for r in all_rows if r["requested_by"] == session["email"]]
    return jsonify(all_rows)

@app.route("/api/purchase-requests/<int:request_id>", methods=["PATCH"])
@admin_required
def review_purchase_request(request_id):
    data = get_request_data(); decision = str(data.get("status", ""))
    if decision not in ("Approved", "Rejected"): return jsonify({"error": "Choose Approved or Rejected"}), 400
    with get_db() as db:
        item = db.execute("SELECT * FROM purchase_requests WHERE id=?", (request_id,)).fetchone()
        if not item: return jsonify({"error": "Request not found"}), 404
        if item["status"] != "Pending": return jsonify({"error": "This request has already been reviewed"}), 400
        db.execute("UPDATE purchase_requests SET status=?, reviewed_by=?, review_note=? WHERE id=?", (decision, session["email"], str(data.get("note", "")), request_id))
        if decision == "Approved":
            db.execute("INSERT INTO expenses(project,description,amount,expense_date,created_by) VALUES(?,?,?,?,?)", (item["project"], f"Approved purchase: {item['material']} from {item['supplier']}", item["estimated_cost"], date.today().isoformat(), session["email"]))
            # Approved requests also appear in the existing Order Tracking module.
            orders.append({
                "id": get_next_id(orders),
                "material": item["material"],
                "supplier": item["supplier"],
                "quantity": item["quantity"],
                "date": date.today().isoformat(),
                "status": "Approved",
                "received": False,
                "requested_by": item["requested_by"]
            })
        requester_email = item["requested_by"]
        request_message = (
            f"Your purchase request #{request_id} for {item['quantity']} {item['material']} "
            f"has been {decision.lower()}."
        )
        if str(data.get("note", "")).strip():
            request_message += f" Admin note: {str(data.get('note')).strip()}"

    create_notification(
        requester_email,
        f"Purchase request {decision.lower()}",
        request_message,
        "purchase_request"
    )
    email_sent = send_email_notification(
        requester_email,
        f"BuildPro: Purchase request {decision}",
        request_message
    )
    return jsonify({
        "message": f"Purchase request {decision.lower()}",
        "email_sent": email_sent
    })

# --------------------------------------------------
# IN-APP NOTIFICATIONS
# --------------------------------------------------

@app.route("/api/notifications", methods=["GET"])
@login_required
def get_notifications():
    create_low_stock_notifications(session["email"])
    with get_db() as db:
        rows = db.execute(
            "SELECT id, title, message, notification_type, is_read, created_at "
            "FROM notifications WHERE user_email=? ORDER BY id DESC LIMIT 100",
            (session["email"],)
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.route("/api/notifications/<int:notification_id>/read", methods=["PATCH"])
@login_required
def mark_notification_read(notification_id):
    with get_db() as db:
        result = db.execute(
            "UPDATE notifications SET is_read=1 WHERE id=? AND user_email=?",
            (notification_id, session["email"])
        )
        if result.rowcount == 0:
            return jsonify({"error": "Notification not found"}), 404
    return jsonify({"message": "Notification marked as read"})


# --------------------------------------------------
# DASHBOARD API
# --------------------------------------------------

@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():

    low_stock_items = [
        material for material in materials
        if material["stock"] <= material["minimum"]
    ]

    recent_orders = sorted(
        orders,
        key=lambda order: order["id"],
        reverse=True
    )[:5]

    return jsonify({
        "total_materials": len(materials),
        "total_suppliers": len(suppliers),
        "total_orders": len(orders),
        "low_stock": len(low_stock_items),
        "recent_orders": recent_orders,
        "low_stock_items": low_stock_items
    })


# --------------------------------------------------
# MATERIAL MANAGEMENT API
# --------------------------------------------------

@app.route("/api/materials", methods=["GET"])
def get_materials():
    return jsonify(materials)


@app.route("/api/materials", methods=["POST"])
@admin_required
def add_material():

    data = get_request_data()

    name = str(data.get("name", "")).strip()
    category = str(data.get("category", "")).strip()
    unit = str(data.get("unit", "")).strip()

    if not name or not category or not unit:
        return jsonify({
            "error": "Name, category and unit are required"
        }), 400

    if any(m["name"].lower() == name.lower() for m in materials):
        return jsonify({
            "error": "Material already exists"
        }), 400

    try:
        stock = float(data.get("stock", 0))
        minimum = float(data.get("minimum", 0))
        price = float(data.get("price", 0))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Stock, minimum and price must be numbers"
        }), 400

    if stock < 0 or minimum < 0 or price < 0:
        return jsonify({
            "error": "Values cannot be negative"
        }), 400

    material = {
        "id": get_next_id(materials),
        "name": name,
        "category": category,
        "unit": unit,
        "stock": stock,
        "minimum": minimum,
        "price": price
    }

    materials.append(material)
    physical_stock[name] = stock

    return jsonify({
        "message": "Material added successfully",
        "material": material
    }), 201


# EDIT MATERIAL

@app.route("/api/materials/<int:material_id>", methods=["PUT"])
@admin_required
def update_material(material_id):

    material = find_material(material_id)

    if material is None:
        return jsonify({"error": "Material not found"}), 404

    data = get_request_data()

    name = str(data.get("name", material["name"])).strip()
    category = str(data.get("category", material["category"])).strip()
    unit = str(data.get("unit", material["unit"])).strip()

    if not name or not category or not unit:
        return jsonify({
            "error": "Name, category and unit are required"
        }), 400

    try:
        stock = float(data.get("stock", material["stock"]))
        minimum = float(data.get("minimum", material["minimum"]))
        price = float(data.get("price", material["price"]))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Stock, minimum and price must be numbers"
        }), 400

    if stock < 0 or minimum < 0 or price < 0:
        return jsonify({
            "error": "Values cannot be negative"
        }), 400

    for item in materials:
        if item["id"] != material_id and item["name"].lower() == name.lower():
            return jsonify({
                "error": "A material with this name already exists"
            }), 400

    old_name = material["name"]

    material.update({
        "name": name,
        "category": category,
        "unit": unit,
        "stock": stock,
        "minimum": minimum,
        "price": price
    })

    # Update inventory name and quantity.
    old_physical_stock = physical_stock.pop(old_name, stock)
    physical_stock[name] = old_physical_stock

    # Update supplier references.
    for supplier in suppliers:
        if supplier["material"].lower() == old_name.lower():
            supplier["material"] = name

    # Update order references.
    for order in orders:
        if order["material"].lower() == old_name.lower():
            order["material"] = name

    # Update previous demand records.
    for record in demand_records:
        if record["material"].lower() == old_name.lower():
            record["material"] = name

    return jsonify({
        "message": "Material updated successfully",
        "material": material
    })


# DELETE MATERIAL

@app.route("/api/materials/<int:material_id>", methods=["DELETE"])
@admin_required
def delete_material(material_id):

    material = find_material(material_id)

    if material is None:
        return jsonify({"error": "Material not found"}), 404

    material_name = material["name"]

    used_by_supplier = any(
        supplier["material"].lower() == material_name.lower()
        for supplier in suppliers
    )

    used_by_order = any(
        order["material"].lower() == material_name.lower()
        for order in orders
    )

    if used_by_supplier or used_by_order:
        return jsonify({
            "error": "Cannot delete this material because it is linked to suppliers or orders"
        }), 400

    materials.remove(material)
    physical_stock.pop(material_name, None)

    return jsonify({
        "message": "Material deleted successfully"
    })


# --------------------------------------------------
# SUPPLIER MANAGEMENT API
# --------------------------------------------------

@app.route("/api/suppliers", methods=["GET"])
def get_suppliers():
    return jsonify(suppliers)


@app.route("/api/suppliers", methods=["POST"])
@admin_required
def add_supplier():

    data = get_request_data()

    name = str(data.get("name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    material_name = get_material_name(data)

    if not name or not phone or not material_name:
        return jsonify({
            "error": "Supplier name, phone and a valid material are required"
        }), 400

    try:
        price = float(data.get("price", 0))
        delivery = int(data.get("delivery", 0))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Price and delivery time must be numbers"
        }), 400

    if price < 0 or delivery < 0:
        return jsonify({
            "error": "Price and delivery time cannot be negative"
        }), 400

    supplier = {
        "id": get_next_id(suppliers),
        "name": name,
        "phone": phone,
        "material": material_name,
        "price": price,
        "delivery": delivery
    }

    suppliers.append(supplier)

    return jsonify({
        "message": "Supplier added successfully",
        "supplier": supplier
    }), 201


# EDIT SUPPLIER

@app.route("/api/suppliers/<int:supplier_id>", methods=["PUT"])
@admin_required
def update_supplier(supplier_id):

    supplier = find_supplier(supplier_id)

    if supplier is None:
        return jsonify({"error": "Supplier not found"}), 404

    data = get_request_data()

    name = str(data.get("name", supplier["name"])).strip()
    phone = str(data.get("phone", supplier["phone"])).strip()
    material_name = get_material_name(data) if (
        "material" in data or "material_id" in data
    ) else supplier["material"]

    if not name or not phone or not material_name:
        return jsonify({
            "error": "Supplier name, phone and a valid material are required"
        }), 400

    try:
        price = float(data.get("price", supplier["price"]))
        delivery = int(data.get("delivery", supplier["delivery"]))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Price and delivery time must be numbers"
        }), 400

    if price < 0 or delivery < 0:
        return jsonify({
            "error": "Price and delivery time cannot be negative"
        }), 400

    old_supplier_name = supplier["name"]

    supplier.update({
        "name": name,
        "phone": phone,
        "material": material_name,
        "price": price,
        "delivery": delivery
    })

    # Update supplier name in existing orders.
    for order in orders:
        if order["supplier"].lower() == old_supplier_name.lower():
            order["supplier"] = name

    return jsonify({
        "message": "Supplier updated successfully",
        "supplier": supplier
    })


# DELETE SUPPLIER

@app.route("/api/suppliers/<int:supplier_id>", methods=["DELETE"])
@admin_required
def delete_supplier(supplier_id):

    supplier = find_supplier(supplier_id)

    if supplier is None:
        return jsonify({"error": "Supplier not found"}), 404

    supplier_name = supplier["name"]

    used_by_order = any(
        order["supplier"].lower() == supplier_name.lower()
        for order in orders
    )

    if used_by_order:
        return jsonify({
            "error": "Cannot delete this supplier because it is linked to an order"
        }), 400

    suppliers.remove(supplier)

    return jsonify({
        "message": "Supplier deleted successfully"
    })


# --------------------------------------------------
# DEMAND ESTIMATION API
# --------------------------------------------------

@app.route("/api/demand", methods=["POST"])
def calculate_demand():

    data = get_request_data()

    project = str(
        data.get("project", data.get("project_name", "Construction Project"))
    ).strip()

    material_name = get_material_name(data)

    if not material_name:
        return jsonify({
            "error": "Please select a valid material"
        }), 400

    material = next(
        m for m in materials
        if m["name"].lower() == material_name.lower()
    )

    required_value = data.get(
        "required",
        data.get(
            "required_quantity",
            data.get("quantity", data.get("total_required", 0))
        )
    )

    try:
        required = float(required_value)
    except (ValueError, TypeError):
        return jsonify({
            "error": "Required quantity must be a number"
        }), 400

    if required < 0:
        return jsonify({
            "error": "Required quantity cannot be negative"
        }), 400

    available = material["stock"]
    shortage = max(required - available, 0)
    estimated_cost = shortage * material["price"]

    record = {
        "id": get_next_id(demand_records),
        "project": project,
        "material": material_name,
        "required": required,
        "unit": material["unit"],
        "available": available,
        "shortage": shortage,
        "estimated_cost": estimated_cost
    }

    demand_records.append(record)

    return jsonify(record)


# --------------------------------------------------
# PURCHASE PLANNING API
# --------------------------------------------------

@app.route("/api/purchase-plan", methods=["GET"])
def generate_purchase_plan():

    items = []
    total_cost = 0

    # Combine demand quantities for each material.
    for material in materials:

        required = sum(
            record["required"]
            for record in demand_records
            if record["material"].lower() == material["name"].lower()
        )

        # If no demand has been entered, plan based on minimum stock.
        if required == 0:
            required = material["minimum"]

        available = material["stock"]
        purchase_quantity = max(required - available, 0)

        estimated_cost = purchase_quantity * material["price"]
        total_cost += estimated_cost

        if purchase_quantity > 0:
            items.append({
                "material": material["name"],
                "required": required,
                "available": available,
                "purchase_quantity": purchase_quantity,
                "unit": material["unit"],
                "estimated_cost": estimated_cost
            })

    return jsonify({
        "items": items,
        "total_cost": total_cost
    })


# --------------------------------------------------
# SUPPLIER COMPARISON API
# --------------------------------------------------

@app.route("/api/suppliers/compare/<int:material_id>", methods=["GET"])
def compare_suppliers(material_id):

    material = find_material(material_id)

    if material is None:
        return jsonify({"error": "Material not found"}), 404

    matching_suppliers = [
        supplier for supplier in suppliers
        if supplier["material"].lower() == material["name"].lower()
    ]

    # Sort by price first, then delivery time.
    matching_suppliers.sort(
        key=lambda supplier: (
            supplier["price"],
            supplier["delivery"]
        )
    )

    recommended = (
        matching_suppliers[0]
        if matching_suppliers else None
    )

    return jsonify({
        "material": material["name"],
        "suppliers": matching_suppliers,
        "recommended": recommended
    })


# --------------------------------------------------
# ORDER TRACKING API
# --------------------------------------------------

@app.route("/api/orders", methods=["GET"])
def get_orders():
    return jsonify(orders)


@app.route("/api/orders", methods=["POST"])
@admin_required
def create_order():

    data = get_request_data()

    material_name = get_material_name(data)
    supplier_name = get_supplier_name(data)

    if not material_name or not supplier_name:
        return jsonify({
            "error": "Please select a valid material and supplier"
        }), 400

    try:
        quantity = float(data.get("quantity", 0))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Quantity must be a number"
        }), 400

    if quantity <= 0:
        return jsonify({
            "error": "Quantity must be greater than zero"
        }), 400

    supplier = next(
        s for s in suppliers
        if s["name"].lower() == supplier_name.lower()
    )

    if supplier["material"].lower() != material_name.lower():
        return jsonify({
            "error": "The selected supplier does not supply this material"
        }), 400

    order = {
        "id": get_next_id(orders),
        "material": material_name,
        "supplier": supplier_name,
        "quantity": quantity,
        "date": date.today().isoformat(),
        "status": "Pending",
        "received": False
    }

    orders.append(order)

    return jsonify({
        "message": "Order created successfully",
        "order": order
    }), 201


# UPDATE ORDER STATUS

@app.route("/api/orders/<int:order_id>", methods=["PATCH"])
@admin_required
def update_order_status(order_id):

    order = next(
        (o for o in orders if o["id"] == order_id),
        None
    )

    if order is None:
        return jsonify({"error": "Order not found"}), 404

    data = get_request_data()
    new_status = str(data.get("status", "")).strip()

    allowed_statuses = [
        "Pending",
        "Approved",
        "Processing",
        "Shipped",
        "Delivered",
        "Cancelled"
    ]

    if new_status not in allowed_statuses:
        return jsonify({
            "error": "Invalid order status"
        }), 400

    if order["status"] in ["Delivered", "Cancelled"]:
        return jsonify({
            "error": "A delivered or cancelled order cannot be changed"
        }), 400

    # Add stock only once when the order is delivered.
    if new_status == "Delivered" and not order["received"]:

        material = next(
            (m for m in materials
             if m["name"].lower() == order["material"].lower()),
            None
        )

        if material is None:
            return jsonify({
                "error": "The material associated with this order no longer exists"
            }), 400

        material["stock"] += order["quantity"]
        order["received"] = True

    previous_status = order["status"]
    order["status"] = new_status

    if previous_status != new_status:
        recipient = order.get("requested_by") or session["email"]
        create_notification(
            recipient,
            "Order status updated",
            f"Order #{order_id} for {order['material']} is now {new_status}.",
            "order_update"
        )

    return jsonify({
        "message": "Order status updated successfully",
        "order": order
    })


# --------------------------------------------------
# INVENTORY RECONCILIATION API
# --------------------------------------------------

@app.route("/api/inventory", methods=["GET"])
def get_inventory():

    result = []

    for material in materials:

        actual = physical_stock.get(
            material["name"],
            material["stock"]
        )

        difference = actual - material["stock"]

        if difference == 0:
            status = "Matched"
        elif difference > 0:
            status = "Physical stock is higher"
        else:
            status = "Stock shortage"

        result.append({
            "material_id": material["id"],
            "material": material["name"],
            "system_stock": material["stock"],
            "physical_stock": actual,
            "difference": difference,
            "status": status
        })

    return jsonify(result)


# UPDATE PHYSICAL STOCK

@app.route("/api/inventory/<int:material_id>", methods=["PATCH"])
@admin_required
def update_physical_stock(material_id):

    material = find_material(material_id)

    if material is None:
        return jsonify({"error": "Material not found"}), 404

    data = get_request_data()

    stock_value = data.get(
        "physical_stock",
        data.get("actual_stock", data.get("stock"))
    )

    if stock_value is None:
        return jsonify({
            "error": "Physical stock value is required"
        }), 400

    try:
        actual = float(stock_value)
    except (ValueError, TypeError):
        return jsonify({
            "error": "Physical stock must be a number"
        }), 400

    if actual < 0:
        return jsonify({
            "error": "Physical stock cannot be negative"
        }), 400

    physical_stock[material["name"]] = actual

    difference = actual - material["stock"]

    return jsonify({
        "message": "Physical stock updated successfully",
        "material": material["name"],
        "system_stock": material["stock"],
        "physical_stock": actual,
        "difference": difference,
        "status": (
            "Matched" if difference == 0
            else "Physical stock is higher" if difference > 0
            else "Stock shortage"
        )
    })


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True)