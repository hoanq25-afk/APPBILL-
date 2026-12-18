
import os
import io
import sqlite3
import base64
import secrets
import requests

from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, jsonify, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import qrcode

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", secrets.token_hex(32))

DATABASE = "database.db"

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")

BANK_ID = os.getenv("BANK_ID", "")
BANK_ACCOUNT = os.getenv("BANK_ACCOUNT", "")
BANK_NAME = os.getenv("BANK_NAME", "FOODIE CAFE")

OLLAMA_URL = os.getenv(
    "OLLAMA_URL", "http://localhost:11434/api/chat"
)
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")


# ==============================
# DATABASE
# ==============================

def get_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    db = get_db()

    db.executescript("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT DEFAULT '',
            price INTEGER NOT NULL,
            image TEXT DEFAULT '',
            available INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT DEFAULT 'Khách hàng',
            order_type TEXT NOT NULL,
            table_number TEXT DEFAULT '',
            total INTEGER NOT NULL,
            status TEXT DEFAULT 'Chờ thanh toán',
            payment_method TEXT DEFAULT 'QR',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER,
            product_name TEXT NOT NULL,
            price INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        );
    """)

    admin = db.execute(
        "SELECT id FROM admins WHERE username=?",
        (ADMIN_USER,)
    ).fetchone()

    if not admin:
        db.execute(
            "INSERT INTO admins(username,password) VALUES (?,?)",
            (
                ADMIN_USER,
                generate_password_hash(ADMIN_PASSWORD)
            )
        )

    count = db.execute(
        "SELECT COUNT(*) FROM products"
    ).fetchone()[0]

    if count == 0:
        products = [
            ("Cà phê đen", "Cà phê", "Cà phê nguyên chất", 25000),
            ("Cà phê sữa", "Cà phê", "Cà phê sữa truyền thống", 30000),
            ("Bạc xỉu", "Cà phê", "Sữa nhiều cà phê ít", 32000),
            ("Trà đào", "Trà", "Trà đào cam sả", 35000),
            ("Trà sữa", "Trà", "Trà sữa trân châu", 40000),
            ("Matcha Latte", "Đồ uống", "Matcha Nhật Bản", 45000),
            ("Hamburger", "Đồ ăn", "Hamburger bò", 55000),
            ("Mì Ý", "Đồ ăn", "Mì Ý sốt bò bằm", 65000),
            ("Khoai tây chiên", "Ăn vặt", "Khoai tây chiên giòn", 30000),
            ("Bánh ngọt", "Ăn vặt", "Bánh ngọt trong ngày", 35000)
        ]

        db.executemany("""
            INSERT INTO products(name,category,description,price)
            VALUES (?,?,?,?)
        """, products)

    db.commit()
    db.close()


# ==============================
# ADMIN AUTHENTICATION
# ==============================

def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return func(*args, **kwargs)
    return wrapper


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        db = get_db()
        admin = db.execute(
            "SELECT * FROM admins WHERE username=?",
            (username,)
        ).fetchone()
        db.close()

        if admin and check_password_hash(
            admin["password"], password
        ):
            session.clear()
            session["admin"] = admin["username"]
            return redirect(url_for("admin_dashboard"))

        flash("Tên đăng nhập hoặc mật khẩu không đúng!")

    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


# ==============================
# CUSTOMER MENU
# ==============================

@app.route("/")
def index():
    db = get_db()

    products = db.execute("""
        SELECT * FROM products
        WHERE available=1
        ORDER BY category, name
    """).fetchall()

    categories = db.execute("""
        SELECT DISTINCT category FROM products
        WHERE available=1
    """).fetchall()

    db.close()

    return render_template(
        "index.html",
        products=products,
        categories=categories
    )


# ==============================
# ADMIN DASHBOARD
# ==============================

@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()

    products = db.execute(
        "SELECT * FROM products ORDER BY id DESC"
    ).fetchall()

    orders = db.execute("""
        SELECT * FROM orders
        ORDER BY id DESC LIMIT 100
    """).fetchall()

    revenue = db.execute("""
        SELECT COALESCE(SUM(total),0)
        FROM orders
        WHERE status='Đã thanh toán'
    """).fetchone()[0]

    order_count = db.execute(
        "SELECT COUNT(*) FROM orders"
    ).fetchone()[0]

    product_count = db.execute(
        "SELECT COUNT(*) FROM products"
    ).fetchone()[0]

    db.close()

    return render_template(
        "admin.html",
        products=products,
        orders=orders,
        revenue=revenue,
        order_count=order_count,
        product_count=product_count
    )


# ==============================
# PRODUCT MANAGEMENT
# ==============================

@app.route("/admin/product/add", methods=["POST"])
@admin_required
def add_product():
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()

    try:
        price = int(request.form.get("price", 0))
    except ValueError:
        price = 0

    if not name or not category or price <= 0:
        flash("Vui lòng nhập thông tin món hợp lệ!")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    db.execute("""
        INSERT INTO products(name,category,description,price)
        VALUES (?,?,?,?)
    """, (name, category, description, price))

    db.commit()
    db.close()

    flash("Thêm sản phẩm thành công!")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/product/update/<int:product_id>",
           methods=["POST"])
@admin_required
def update_product(product_id):
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()

    try:
        price = int(request.form.get("price", 0))
    except ValueError:
        price = 0

    if not name or not category or price <= 0:
        flash("Thông tin sản phẩm không hợp lệ!")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    db.execute("""
        UPDATE products
        SET name=?, category=?, price=?
        WHERE id=?
    """, (name, category, price, product_id))

    db.commit()
    db.close()

    flash("Cập nhật sản phẩm thành công!")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/product/delete/<int:product_id>",
           methods=["POST"])
@admin_required
def delete_product(product_id):
    db = get_db()

    db.execute("""
        UPDATE products SET available=0 WHERE id=?
    """, (product_id,))

    db.commit()
    db.close()

    flash("Đã ngừng kinh doanh sản phẩm!")
    return redirect(url_for("admin_dashboard"))


# ==============================
# CREATE ORDER
# ==============================

@app.route("/api/order", methods=["POST"])
def create_order():
    data = request.get_json(silent=True) or {}

    items = data.get("items", [])
    order_type = data.get("order_type", "")
    table_number = str(data.get("table_number", ""))[:20]
    customer_name = str(
        data.get("customer_name", "Khách hàng")
    )[:100]

    if order_type not in ["Tại quán", "Mang về"]:
        return jsonify(error="Hình thức đặt hàng không hợp lệ"), 400

    if not isinstance(items, list) or not items or len(items) > 50:
        return jsonify(error="Giỏ hàng không hợp lệ"), 400

    db = get_db()

    try:
        validated_items = []
        total = 0

        for item in items:
            try:
                product_id = int(item["id"])
                quantity = int(item["quantity"])
            except (KeyError, ValueError, TypeError):
                return jsonify(error="Thông tin món không hợp lệ"), 400

            if quantity < 1 or quantity > 99:
                return jsonify(error="Số lượng không hợp lệ"), 400

            product = db.execute("""
                SELECT id,name,price FROM products
                WHERE id=? AND available=1
            """, (product_id,)).fetchone()

            if not product:
                return jsonify(error="Sản phẩm không tồn tại"), 400

            subtotal = product["price"] * quantity
            total += subtotal

            validated_items.append((
                product["id"],
                product["name"],
                product["price"],
                quantity
            ))

        cursor = db.execute("""
            INSERT INTO orders(
                customer_name,order_type,table_number,
                total,status,created_at
            )
            VALUES (?,?,?,?,?,?)
        """, (
            customer_name,
            order_type,
            table_number if order_type == "Tại quán" else "",
            total,
            "Chờ thanh toán",
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))

        order_id = cursor.lastrowid

        for product_id, name, price, quantity in validated_items:
            db.execute("""
                INSERT INTO order_items(
                    order_id,product_id,product_name,price,quantity
                )
                VALUES (?,?,?,?,?)
            """, (
                order_id,
                product_id,
                name,
                price,
                quantity
            ))

        db.commit()

        return jsonify(
            success=True,
            order_id=order_id,
            total=total,
            message="Tạo đơn hàng thành công!"
        )

    finally:
        db.close()


# ==============================
# PAYMENT QR
# ==============================

def create_qr(amount, order_id):
    if not BANK_ID or not BANK_ACCOUNT:
        return None

    content = (
        f"https://img.vietqr.io/image/"
        f"{BANK_ID}-{BANK_ACCOUNT}-compact2.png"
        f"?amount={amount}"
        f"&addInfo=FOODIE{order_id}"
        f"&accountName={BANK_NAME}"
    )

    try:
        response = requests.get(content, timeout=10)
        response.raise_for_status()

        if not response.headers.get("Content-Type", "").startswith("image/"):
            return None

        return base64.b64encode(response.content).decode()

    except requests.RequestException:
        return None


@app.route("/checkout/<int:order_id>")
def checkout(order_id):
    db = get_db()

    order = db.execute(
        "SELECT * FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()

    if not order:
        db.close()
        return "Không tìm thấy đơn hàng", 404

    items = db.execute("""
        SELECT * FROM order_items WHERE order_id=?
    """, (order_id,)).fetchall()

    db.close()

    qr = create_qr(order["total"], order_id)

    return render_template(
        "checkout.html",
        order=order,
        items=items,
        qr=qr
    )


# ==============================
# ORDER PAYMENT STATUS
# ==============================

@app.route("/api/order/<int:order_id>/status")
def order_status(order_id):
    db = get_db()

    order = db.execute(
        "SELECT status FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()

    db.close()

    if not order:
        return jsonify(error="Không tìm thấy đơn hàng"), 404

    return jsonify(status=order["status"])


@app.route("/admin/order/confirm/<int:order_id>",
           methods=["POST"])
@admin_required
def confirm_payment(order_id):
    db = get_db()

    db.execute("""
        UPDATE orders
        SET status='Đã thanh toán'
        WHERE id=? AND status='Chờ thanh toán'
    """, (order_id,))

    db.commit()
    db.close()

    flash("Đã cập nhật trạng thái thanh toán!")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/order/cancel/<int:order_id>",
           methods=["POST"])
@admin_required
def cancel_order(order_id):
    db = get_db()

    db.execute("""
        UPDATE orders
        SET status='Đã hủy'
        WHERE id=? AND status='Chờ thanh toán'
    """, (order_id,))

    db.commit()
    db.close()

    return redirect(url_for("admin_dashboard"))


# ==============================
# AI CHATBOT
# ==============================

@app.route("/api/chat", methods=["POST"])
def chatbot():
    data = request.get_json(silent=True) or {}
    question = str(data.get("message", "")).strip()

    if not question or len(question) > 1000:
        return jsonify(error="Tin nhắn không hợp lệ"), 400

    db = get_db()
    products = db.execute("""
        SELECT name,category,price
        FROM products WHERE available=1
    """).fetchall()
    db.close()

    menu = "\n".join(
        f"- {p['name']} ({p['category']}): {p['price']:,} VND"
        for p in products
    )

    system_prompt = f"""
Bạn là trợ lý AI của Foodie Café.
Nhiệm vụ:
- Tư vấn món ăn và đồ uống.
- Giới thiệu món phù hợp.
- Giải đáp về menu và giá.
- Gợi ý combo tiết kiệm.
- Giao tiếp bằng tiếng Việt thân thiện.

Chỉ sử dụng menu và giá dưới đây.
Không tự ý thay đổi giá hoặc xác nhận thanh toán.

MENU:
{menu}
"""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": question}
                ],
                "stream": False
            },
            timeout=60
        )

        response.raise_for_status()
        result = response.json()

        answer = result.get("message", {}).get(
            "content",
            "Xin lỗi, tôi chưa thể trả lời."
        )

        return jsonify(answer=answer)

    except requests.RequestException:
        return jsonify(
            answer="Chatbot AI hiện chưa kết nối được. "
                   "Bạn vui lòng thử lại sau!"
        ), 503


# ==============================
# START APPLICATION
# ==============================

if __name__ == "__main__":
    init_db()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
