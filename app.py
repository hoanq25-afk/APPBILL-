import os
import json
import hmac
import hashlib
import sqlite3
import uuid
from datetime import datetime
from io import BytesIO

import streamlit as st
import requests
import qrcode
from PIL import Image

# ============================================================
# F&B ORDERING APP - Streamlit + SQLite
# Run: streamlit run app.py
# ============================================================

APP_TITLE = "Mộc Café & Kitchen"
DB_PATH = os.getenv("FNB_DB_PATH", "fnb_store.db")

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="🍜",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------- DATABASE -------------------------

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str, salt: bytes = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        calculated = hash_password(password, bytes.fromhex(salt_hex)).split("$", 1)[1]
        return hmac.compare_digest(calculated, digest_hex)
    except Exception:
        return False


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS admins (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS menu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT DEFAULT '',
            price INTEGER NOT NULL CHECK(price >= 0),
            available INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            customer_name TEXT DEFAULT '',
            order_type TEXT NOT NULL,
            table_number TEXT DEFAULT '',
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            total INTEGER NOT NULL,
            payment_method TEXT NOT NULL,
            payment_status TEXT NOT NULL DEFAULT 'Chưa xác nhận',
            order_status TEXT NOT NULL DEFAULT 'Mới tiếp nhận'
        );
        """)

        admin = conn.execute(
            "SELECT username FROM admins WHERE username = ?", ("admin",)
        ).fetchone()
        if not admin:
            # Demo account. Change this password immediately after first login.
            conn.execute(
                "INSERT INTO admins(username, password_hash) VALUES (?, ?)",
                ("admin", hash_password("Admin@123")),
            )

        count = conn.execute("SELECT COUNT(*) AS n FROM menu").fetchone()["n"]
        if count == 0:
            sample_items = [
                ("Cà phê sữa đá", "Đồ uống", "Cà phê đậm vị, sữa đặc", 29000, 1),
                ("Bạc xỉu", "Đồ uống", "Cà phê nhẹ và nhiều sữa", 32000, 1),
                ("Trà đào cam sả", "Đồ uống", "Trà đào thơm mát", 35000, 1),
                ("Matcha latte", "Đồ uống", "Matcha và sữa tươi", 39000, 1),
                ("Cơm gà sốt teriyaki", "Món chính", "Cơm nóng, gà áp chảo", 59000, 1),
                ("Mì trộn bò", "Món chính", "Mì trộn sốt đặc biệt", 55000, 1),
                ("Bánh mì gà xé", "Ăn nhẹ", "Bánh mì giòn, gà xé", 35000, 1),
                ("Khoai tây chiên", "Ăn nhẹ", "Khoai tây chiên giòn", 29000, 1),
            ]
            conn.executemany(
                """INSERT INTO menu(name, category, description, price, available)
                   VALUES (?, ?, ?, ?, ?)""",
                sample_items,
            )
        conn.commit()


def get_menu(available_only=False):
    with get_conn() as conn:
        sql = "SELECT * FROM menu"
        if available_only:
            sql += " WHERE available = 1"
        sql += " ORDER BY category, name"
        return conn.execute(sql).fetchall()


def create_order(customer_name, order_type, table_number, items, subtotal,
                 payment_method, payment_status="Chưa xác nhận"):
    order_code = "MC" + datetime.now().strftime("%y%m%d") + uuid.uuid4().hex[:5].upper()
    now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO orders
            (order_code, created_at, customer_name, order_type, table_number,
             items_json, subtotal, total, payment_method, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order_code, now, customer_name, order_type, table_number,
                json.dumps(items, ensure_ascii=False), subtotal, subtotal,
                payment_method, payment_status,
            ),
        )
        conn.commit()
    return order_code


def get_orders(limit=300):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()


def update_order_field(order_id, field, value):
    allowed = {"order_status", "payment_status"}
    if field not in allowed:
        return
    with get_conn() as conn:
        conn.execute(f"UPDATE orders SET {field} = ? WHERE id = ?", (value, order_id))
        conn.commit()


init_db()

# ------------------------- HELPERS -------------------------

def money(value):
    return f"{int(value):,} đ".replace(",", ".")


def make_qr_image(amount, order_code):
    """Create VietQR when bank details are configured; otherwise create a demo QR."""
    bank_id = os.getenv("VIETQR_BANK_ID", "").strip()
    account_no = os.getenv("VIETQR_ACCOUNT_NO", "").strip()
    account_name = os.getenv("VIETQR_ACCOUNT_NAME", "").strip()
    if bank_id and account_no:
        url = (
            f"https://img.vietqr.io/image/{bank_id}-{account_no}-compact2.png"
            f"?amount={int(amount)}&addInfo={order_code}"
        )
        if account_name:
            from urllib.parse import quote
            url += f"&accountName={quote(account_name)}"
        try:
            response = requests.get(url, timeout=12)
            response.raise_for_status()
            return Image.open(BytesIO(response.content)).convert("RGB"), True
        except Exception:
            pass

    # Demo QR: contains payment instructions, not a bank payment QR.
    payload = (
        f"THANH TOAN DEMO | {APP_TITLE} | Ma don: {order_code} | "
        f"So tien: {int(amount)} VND. Cau hinh VIETQR_BANK_ID va "
        "VIETQR_ACCOUNT_NO de tao QR chuyen khoan."
    )
    qr = qrcode.QRCode(box_size=7, border=3)
    qr.add_data(payload)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB"), False


def admin_login(username, password):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash FROM admins WHERE username = ?", (username,)
        ).fetchone()
    return bool(row and verify_password(password, row["password_hash"]))


def change_admin_password(username, new_password):
    with get_conn() as conn:
        conn.execute(
            "UPDATE admins SET password_hash = ? WHERE username = ?",
            (hash_password(new_password), username),
        )
        conn.commit()


# ------------------------- SESSION STATE -------------------------

if "cart" not in st.session_state:
    st.session_state.cart = {}
if "admin_logged_in" not in st.session_state:
    st.session_state.admin_logged_in = False
if "admin_username" not in st.session_state:
    st.session_state.admin_username = ""
if "last_order" not in st.session_state:
    st.session_state.last_order = None


# ------------------------- SIDEBAR / NAVIGATION -------------------------

st.sidebar.title("🍃 Mộc Café & Kitchen")
st.sidebar.caption("Hệ thống quản lý và đặt món F&B")
page = st.sidebar.radio(
    "Điều hướng",
    ["Đặt món", "Tra cứu đơn hàng", "Chatbot AI", "Admin"],
    index=0,
)
st.sidebar.divider()
st.sidebar.caption("Khách hàng và nhân viên sử dụng không cần đăng nhập.")

# ------------------------- CUSTOMER: ORDERING -------------------------

def render_ordering():
    st.title("🍜 Menu & Đặt món")
    st.write("Chọn món, số lượng và hình thức nhận món. Không cần tạo tài khoản.")

    menu_rows = get_menu(available_only=True)
    if not menu_rows:
        st.info("Hiện chưa có món nào đang được bán.")
        return

    categories = ["Tất cả"] + sorted({row["category"] for row in menu_rows})
    selected_category = st.selectbox("Danh mục món", categories)
    filtered = [
        row for row in menu_rows
        if selected_category == "Tất cả" or row["category"] == selected_category
    ]

    st.subheader("Thực đơn")
    cols = st.columns(2)
    for index, item in enumerate(filtered):
        with cols[index % 2]:
            with st.container(border=True):
                st.markdown(f"**{item['name']}**")
                st.caption(item["description"] or item["category"])
                st.write(f"**{money(item['price'])}**")
                current_qty = st.session_state.cart.get(str(item["id"]), {}).get("qty", 0)
                qty = st.number_input(
                    "Số lượng",
                    min_value=0,
                    max_value=30,
                    value=int(current_qty),
                    step=1,
                    key=f"qty_{item['id']}",
                )
                if qty > 0:
                    st.session_state.cart[str(item["id"])] = {
                        "id": item["id"],
                        "name": item["name"],
                        "price": item["price"],
                        "qty": int(qty),
                    }
                else:
                    st.session_state.cart.pop(str(item["id"]), None)

    st.divider()
    st.subheader("🛒 Giỏ hàng")
    cart_items = list(st.session_state.cart.values())
    if not cart_items:
        st.info("Giỏ hàng đang trống. Hãy chọn món ở phía trên.")
        return

    subtotal = sum(x["price"] * x["qty"] for x in cart_items)
    for item in cart_items:
        st.write(
            f"- {item['name']} × {item['qty']} — "
            f"{money(item['price'] * item['qty'])}"
        )
    st.markdown(f"### Tổng thanh toán: {money(subtotal)}")

    with st.form("checkout_form"):
        customer_name = st.text_input("Tên khách hàng (không bắt buộc)")
        order_type = st.radio(
            "Hình thức nhận món",
            ["Ăn tại quán", "Mang về"],
            horizontal=True,
        )
        table_number = ""
        if order_type == "Ăn tại quán":
            table_number = st.text_input("Số bàn (nếu đã có)")
        payment_method = st.radio(
            "Phương thức thanh toán",
            ["Thanh toán tại quầy", "Chuyển khoản QR"],
            horizontal=True,
        )
        submitted = st.form_submit_button(
            "Xác nhận đặt món",
            type="primary",
            use_container_width=True,
        )

    if submitted:
        if payment_method == "Chuyển khoản QR":
            payment_status = "Chờ xác nhận chuyển khoản"
        else:
            payment_status = "Thanh toán tại quầy"
        order_code = create_order(
            customer_name.strip(), order_type, table_number.strip(),
            cart_items, subtotal, payment_method, payment_status,
        )
        st.session_state.last_order = {
            "code": order_code,
            "total": subtotal,
            "payment_method": payment_method,
            "order_type": order_type,
        }
        st.session_state.cart = {}
        st.success(f"Đặt món thành công! Mã đơn hàng: {order_code}")
        if payment_method == "Chuyển khoản QR":
            qr_img, is_real_vietqr = make_qr_image(subtotal, order_code)
            st.image(qr_img, width=260, caption="Quét mã QR để thanh toán")
            if is_real_vietqr:
                st.success("Đây là mã VietQR theo thông tin tài khoản cửa hàng đã cấu hình.")
            else:
                st.warning(
                    "Đây là QR hướng dẫn DEMO, chưa phải QR chuyển khoản ngân hàng. "
                    "Admin cần cấu hình tài khoản VietQR trong biến môi trường."
                )
            st.write(f"Nội dung chuyển khoản: **{order_code}**")
            st.write(f"Số tiền: **{money(subtotal)}**")
        else:
            st.info("Vui lòng thanh toán tại quầy. Nhân viên có thể tra cứu đơn bằng mã đơn.")

    if st.session_state.last_order:
        last = st.session_state.last_order
        st.caption(
            f"Đơn gần nhất: {last['code']} · {last['order_type']} · "
            f"{money(last['total'])}"
        )


# ------------------------- CUSTOMER / STAFF: ORDER LOOKUP -------------------------

def render_order_lookup():
    st.title("🔎 Tra cứu đơn hàng")
    code = st.text_input("Nhập mã đơn hàng", placeholder="Ví dụ: MC261218ABCDE")
    if st.button("Tra cứu", type="primary"):
        with get_conn() as conn:
            order = conn.execute(
                "SELECT * FROM orders WHERE order_code = ?", (code.strip().upper(),)
            ).fetchone()
        if not order:
            st.error("Không tìm thấy đơn hàng. Vui lòng kiểm tra lại mã đơn.")
        else:
            st.success(f"Đơn hàng {order['order_code']}")
            c1, c2, c3 = st.columns(3)
            c1.metric("Tổng tiền", money(order["total"]))
            c2.metric("Trạng thái đơn", order["order_status"])
            c3.metric("Thanh toán", order["payment_status"])
            st.write(f"**Thời gian:** {order['created_at']}")
            st.write(f"**Hình thức:** {order['order_type']}")
            if order["table_number"]:
                st.write(f"**Số bàn:** {order['table_number']}")
            st.write("**Chi tiết món:**")
            for item in json.loads(order["items_json"]):
                st.write(
                    f"- {item['name']} × {item['qty']} — "
                    f"{money(item['price'] * item['qty'])}"
                )


# ------------------------- ADMIN -------------------------

def render_admin():
    st.title("🔐 Admin - Quản lý cửa hàng")
    if not st.session_state.admin_logged_in:
        st.write("Khu vực dành riêng cho chủ cửa hàng / quản lý.")
        with st.form("admin_login_form"):
            username = st.text_input("Tên đăng nhập", value="admin")
            password = st.text_input("Mật khẩu", type="password")
            login = st.form_submit_button("Đăng nhập", type="primary")
        if login:
            if admin_login(username.strip(), password):
                st.session_state.admin_logged_in = True
                st.session_state.admin_username = username.strip()
                st.rerun()
            else:
                st.error("Sai tên đăng nhập hoặc mật khẩu.")
        st.info(
            "Tài khoản demo lần đầu: admin / Admin@123. "
            "Hãy đăng nhập và đổi mật khẩu ngay trong mục Bảo mật."
        )
        return

    top1, top2 = st.columns([5, 1])
    top1.success(f"Đã đăng nhập: {st.session_state.admin_username}")
    if top2.button("Đăng xuất"):
        st.session_state.admin_logged_in = False
        st.session_state.admin_username = ""
        st.rerun()

    tab_dashboard, tab_menu, tab_orders, tab_security, tab_settings = st.tabs(
        ["Tổng quan", "Quản lý menu & giá", "Quản lý đơn hàng", "Bảo mật", "Cấu hình QR"]
    )

    with tab_dashboard:
        orders = get_orders(limit=1000)
        today = datetime.now().strftime("%d/%m/%Y")
        today_orders = [o for o in orders if o["created_at"].startswith(today)]
        revenue = sum(o["total"] for o in today_orders)
        a, b, c = st.columns(3)
        a.metric("Đơn hàng hôm nay", len(today_orders))
        b.metric("Doanh thu đơn đã ghi nhận hôm nay", money(revenue))
        c.metric("Tổng đơn trong hệ thống", len(orders))
        st.subheader("Đơn hàng mới nhất")
        if orders:
            data = [{
                "Mã đơn": o["order_code"],
                "Thời gian": o["created_at"],
                "Khách hàng": o["customer_name"] or "Khách lẻ",
                "Hình thức": o["order_type"],
                "Tổng tiền": money(o["total"]),
                "Thanh toán": o["payment_status"],
                "Trạng thái": o["order_status"],
            } for o in orders[:15]]
            st.dataframe(data, use_container_width=True, hide_index=True)
        else:
            st.info("Chưa có đơn hàng.")

    with tab_menu:
        st.subheader("Danh sách món ăn và đồ uống")
        rows = get_menu()
        if rows:
            for item in rows:
                with st.container(border=True):
                    c1, c2, c3, c4 = st.columns([3, 1.5, 1.5, 1])
                    c1.markdown(f"**{item['name']}**")
                    c1.caption(f"{item['category']} · {item['description']}")
                    c2.write(money(item["price"]))
                    c3.write("Đang bán" if item["available"] else "Tạm ẩn")
                    if c4.button("Sửa", key=f"edit_{item['id']}"):
                        st.session_state.edit_menu_id = item["id"]

        edit_id = st.session_state.get("edit_menu_id")
        if edit_id:
            selected = next((x for x in rows if x["id"] == edit_id), None)
            if selected:
                st.markdown("---")
                st.markdown(f"**Cập nhật món: {selected['name']}**")
                with st.form(f"edit_menu_{edit_id}"):
                    name = st.text_input("Tên món", value=selected["name"])
                    category = st.selectbox(
                        "Danh mục",
                        ["Đồ uống", "Món chính", "Ăn nhẹ", "Tráng miệng", "Khác"],
                        index=(["Đồ uống", "Món chính", "Ăn nhẹ", "Tráng miệng", "Khác"]
                               .index(selected["category"])
                               if selected["category"] in
                               ["Đồ uống", "Món chính", "Ăn nhẹ", "Tráng miệng", "Khác"]
                               else 4),
                    )
                    description = st.text_input(
                        "Mô tả", value=selected["description"] or ""
                    )
                    price = st.number_input(
                        "Giá bán (VND)", min_value=0, max_value=10000000,
                        value=int(selected["price"]), step=1000,
                    )
                    available = st.checkbox(
                        "Đang bán", value=bool(selected["available"])
                    )
                    save = st.form_submit_button("Lưu thay đổi", type="primary")
                if save:
                    with get_conn() as conn:
                        conn.execute(
                            """UPDATE menu SET name=?, category=?, description=?,
                               price=?, available=? WHERE id=?""",
                            (name.strip(), category, description.strip(),
                             int(price), int(available), edit_id),
                        )
                        conn.commit()
                    st.session_state.pop("edit_menu_id", None)
                    st.success("Đã cập nhật món ăn / giá bán.")
                    st.rerun()

        st.divider()
        st.subheader("Thêm món mới")
        with st.form("add_menu_form", clear_on_submit=True):
            new_name = st.text_input("Tên món mới")
            new_category = st.selectbox(
                "Danh mục món mới",
                ["Đồ uống", "Món chính", "Ăn nhẹ", "Tráng miệng", "Khác"],
            )
            new_description = st.text_input("Mô tả món mới")
            new_price = st.number_input(
                "Giá bán (VND)", min_value=0, max_value=10000000,
                value=30000, step=1000,
            )
            add = st.form_submit_button("Thêm vào menu")
        if add:
            if not new_name.strip():
                st.error("Vui lòng nhập tên món.")
            else:
                with get_conn() as conn:
                    conn.execute(
                        """INSERT INTO menu(name, category, description, price, available)
                           VALUES (?, ?, ?, ?, 1)""",
                        (new_name.strip(), new_category, new_description.strip(),
                         int(new_price)),
                    )
                    conn.commit()
                st.success("Đã thêm món mới.")
                st.rerun()

    with tab_orders:
        st.subheader("Quản lý đơn hàng")
        orders = get_orders(limit=500)
        if not orders:
            st.info("Chưa có đơn hàng.")
        else:
            for order in orders:
                with st.expander(
                    f"{order['order_code']} · {order['created_at']} · "
                    f"{money(order['total'])} · {order['order_status']}"
                ):
                    st.write(f"Khách hàng: {order['customer_name'] or 'Khách lẻ'}")
                    st.write(f"Hình thức: {order['order_type']}")
                    if order["table_number"]:
                        st.write(f"Số bàn: {order['table_number']}")
                    for item in json.loads(order["items_json"]):
                        st.write(
                            f"- {item['name']} × {item['qty']} — "
                            f"{money(item['price'] * item['qty'])}"
                        )
                    st.write(f"Phương thức: {order['payment_method']}")
                    col1, col2 = st.columns(2)
                    with col1:
                        new_order_status = st.selectbox(
                            "Trạng thái đơn",
                            ["Mới tiếp nhận", "Đang chuẩn bị", "Sẵn sàng", "Đã giao", "Đã hủy"],
                            index=["Mới tiếp nhận", "Đang chuẩn bị", "Sẵn sàng",
                                   "Đã giao", "Đã hủy"].index(order["order_status"]),
                            key=f"os_{order['id']}",
                        )
                        if st.button("Cập nhật đơn", key=f"save_os_{order['id']}"):
                            update_order_field(order["id"], "order_status", new_order_status)
                            st.success("Đã cập nhật trạng thái đơn.")
                            st.rerun()
                    with col2:
                        payment_options = [
                            "Chưa xác nhận", "Chờ xác nhận chuyển khoản",
                            "Đã thanh toán", "Thanh toán tại quầy", "Hoàn tiền",
                        ]
                        current_payment = order["payment_status"]
                        payment_index = payment_options.index(current_payment) if current_payment in payment_options else 0
                        new_payment = st.selectbox(
                            "Trạng thái thanh toán",
                            payment_options,
                            index=payment_index,
                            key=f"ps_{order['id']}",
                        )
                        if st.button("Cập nhật thanh toán", key=f"save_ps_{order['id']}"):
                            update_order_field(order["id"], "payment_status", new_payment)
                            st.success("Đã cập nhật thanh toán.")
                            st.rerun()

    with tab_security:
        st.subheader("Đổi mật khẩu Admin")
        with st.form("change_password_form"):
            current_password = st.text_input("Mật khẩu hiện tại", type="password")
            new_password = st.text_input("Mật khẩu mới", type="password")
            confirm_password = st.text_input("Nhập lại mật khẩu mới", type="password")
            change = st.form_submit_button("Đổi mật khẩu")
        if change:
            if not admin_login(st.session_state.admin_username, current_password):
                st.error("Mật khẩu hiện tại không chính xác.")
            elif len(new_password) < 10:
                st.error("Mật khẩu mới cần ít nhất 10 ký tự.")
            elif new_password != confirm_password:
                st.error("Hai mật khẩu mới không khớp.")
            else:
                change_admin_password(st.session_state.admin_username, new_password)
                st.success("Đã đổi mật khẩu. Hãy đăng xuất và đăng nhập lại.")

        st.warning(
            "Bản mẫu phù hợp cho demo/đồ án. Khi triển khai thực tế cần HTTPS, "
            "quản lý secret an toàn, phân quyền nhân viên, sao lưu dữ liệu và "
            "cơ chế xác minh thanh toán từ ngân hàng."
        )

    with tab_settings:
        st.subheader("Cấu hình VietQR")
        st.write(
            "Để tạo QR chuyển khoản thật, thiết lập các biến môi trường "
            "`VIETQR_BANK_ID`, `VIETQR_ACCOUNT_NO`, `VIETQR_ACCOUNT_NAME` "
            "trên máy chủ chạy ứng dụng."
        )
        st.code(
            "VIETQR_BANK_ID=MB\n"
            "VIETQR_ACCOUNT_NO=0123456789\n"
            "VIETQR_ACCOUNT_NAME=NGUYEN VAN A",
            language="bash",
        )
        st.caption(
            "Ví dụ minh họa. Hãy thay bằng mã ngân hàng và tài khoản nhận tiền của cửa hàng."
        )


# ------------------------- AI CHATBOT -------------------------

def chatbot_answer(question, menu_rows):
    """Use OpenAI when OPENAI_API_KEY is set; otherwise provide local FAQ support."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    menu_text = "\n".join(
        f"- {m['name']}: {money(m['price'])} ({m['category']})"
        for m in menu_rows
    )
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            response = client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"Bạn là chatbot hỗ trợ khách hàng của {APP_TITLE}. "
                            "Trả lời bằng tiếng Việt, ngắn gọn, lịch sự. "
                            "Chỉ tư vấn dựa trên menu và thông tin được cung cấp. "
                            "Không tự xác nhận thanh toán hoặc thay đổi đơn hàng.\n"
                            f"Menu hiện tại:\n{menu_text}\n"
                            "Cửa hàng có hình thức ăn tại quán và mang về. "
                            "Khách đặt món trực tiếp trên trang Đặt món."
                        ),
                    },
                    {"role": "user", "content": question},
                ],
                temperature=0.4,
            )
            return response.choices[0].message.content.strip()
        except Exception as exc:
            return (
                "Chatbot AI hiện chưa kết nối được. Bạn có thể hỏi về menu, giá, "
                "cách đặt món hoặc thanh toán. "
                f"(Chi tiết kỹ thuật: {str(exc)[:160]})"
            )

    q = question.lower()
    if any(word in q for word in ["giá", "menu", "món", "uống", "ăn gì"]):
        return "Đây là menu và giá hiện tại:\n" + "\n".join(
            f"• {m['name']}: {money(m['price'])}" for m in menu_rows
        )
    if any(word in q for word in ["đặt", "order", "mua"]):
        return "Bạn vào mục **Đặt món**, chọn món và số lượng, chọn ăn tại quán hoặc mang về rồi xác nhận đơn nhé."
    if any(word in q for word in ["qr", "chuyển khoản", "thanh toán"]):
        return "Bạn có thể chọn **Chuyển khoản QR** khi xác nhận đơn. Nếu QR chưa hiển thị thông tin ngân hàng, cửa hàng cần cấu hình VietQR."
    if any(word in q for word in ["mang về", "take away", "tại quán", "ăn tại"]):
        return "Cửa hàng hỗ trợ cả hai hình thức: ăn tại quán và mang về. Bạn chọn hình thức ở bước xác nhận đơn."
    if any(word in q for word in ["giờ", "mở cửa", "địa chỉ"]):
        return "Bạn vui lòng liên hệ trực tiếp cửa hàng để xác nhận giờ mở cửa và địa chỉ."
    return (
        "Mình có thể hỗ trợ bạn xem menu và giá, hướng dẫn đặt món, "
        "hình thức ăn tại quán/mang về và thanh toán QR. Bạn muốn hỏi nội dung nào?"
    )


def render_chatbot():
    st.title("💬 Chatbot AI hỗ trợ khách hàng")
    st.caption("Hỏi về menu, giá cả, đặt món và thanh toán.")
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = [
            {"role": "assistant", "content": "Xin chào! Mình có thể giúp gì cho bạn hôm nay? 😊"}
        ]

    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Nhập câu hỏi của bạn...")
    if prompt:
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        answer = chatbot_answer(prompt, get_menu(available_only=True))
        st.session_state.chat_history.append({"role": "assistant", "content": answer})
        st.rerun()

    if st.button("Xóa hội thoại"):
        st.session_state.chat_history = []
        st.rerun()


# ------------------------- PAGE ROUTER -------------------------

if page == "Đặt món":
    render_ordering()
elif page == "Tra cứu đơn hàng":
    render_order_lookup()
elif page == "Chatbot AI":
    render_chatbot()
else:
    render_admin()

st.sidebar.divider()
st.sidebar.caption("Chatbot AI hỗ trợ khách hàng · Không cần đăng nhập.")
