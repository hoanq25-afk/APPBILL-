import hashlib
import hmac
import os
import re
import uuid
from datetime import datetime
from io import BytesIO
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
import requests
import streamlit as st
from PIL import Image
from supabase import Client, create_client

# ============================================================
# F&B ORDERING APP - Streamlit + Supabase
# Run: streamlit run app.py
# ============================================================

APP_TITLE = "Mộc Café & Kitchen"
DEFAULT_ADMIN_PASSWORD = "Admin@123"  # chỉ dùng khi chưa đặt ADMIN_PASSWORD trong Secrets
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# Giá trị lưu trong database (tiếng Anh) <-> chữ hiển thị trên app (tiếng Việt)
ORDER_TYPE_LABELS = {"dine_in": "Ăn tại quán", "takeaway": "Mang về"}
PAYMENT_METHOD_LABELS = {"cash": "Thanh toán tại quầy", "qr": "Chuyển khoản QR"}
PAYMENT_STATUS_LABELS = {"unpaid": "Chưa thanh toán", "paid": "Đã thanh toán"}
ORDER_STATUS_LABELS = {
    "pending": "Mới tiếp nhận",
    "preparing": "Đang chuẩn bị",
    "ready": "Sẵn sàng",
    "completed": "Đã giao",
    "cancelled": "Đã hủy",
}

ADMINS_SQL = """create table if not exists public.admins (
  username      text primary key,
  password_hash text not null,
  created_at    timestamptz not null default now()
);
alter table public.admins enable row level security;"""

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="🍜",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------- CONFIG / SUPABASE -------------------------

def get_secret(name, default=""):
    """Đọc cấu hình từ Streamlit Secrets, nếu không có thì đọc biến môi trường."""
    try:
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()


@st.cache_resource(show_spinner=False)
def get_supabase() -> Client:
    url = get_secret("SUPABASE_URL")
    key = get_secret("SUPABASE_KEY") or get_secret("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise RuntimeError("Thiếu SUPABASE_URL hoặc SUPABASE_KEY.")
    return create_client(url, key)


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


@st.cache_resource(show_spinner=False)
def init_db():
    """Kiểm tra các bảng đã tồn tại và tạo tài khoản admin lần đầu."""
    sb = get_supabase()
    for table in ["categories", "menu_items", "orders", "order_items",
                  "chat_messages", "admins"]:
        sb.table(table).select("*").limit(1).execute()

    existing = sb.table("admins").select("username").eq("username", "admin").limit(1).execute()
    if not existing.data:
        initial_password = get_secret("ADMIN_PASSWORD") or DEFAULT_ADMIN_PASSWORD
        sb.table("admins").insert({
            "username": "admin",
            "password_hash": hash_password(initial_password),
        }).execute()
    return True


def bootstrap():
    try:
        get_supabase()
    except Exception as exc:
        st.error("Chưa kết nối được Supabase.")
        st.write("Thêm 2 dòng sau vào **Secrets** của app (hoặc file `.streamlit/secrets.toml`):")
        st.code(
            'SUPABASE_URL = "https://xxxxxxxx.supabase.co"\n'
            'SUPABASE_KEY = "service_role_key_của_bạn"',
            language="toml",
        )
        st.caption(f"Chi tiết: {exc}")
        st.stop()

    try:
        init_db()
    except Exception as exc:
        st.error("Không đọc được các bảng trong Supabase.")
        st.write(
            "Hãy kiểm tra: (1) đã chạy file `moc_cafe_schema.sql`; "
            "(2) đã tạo bảng `admins` bằng đoạn SQL dưới đây; "
            "(3) `SUPABASE_KEY` là key **service_role** (không phải anon)."
        )
        st.code(ADMINS_SQL, language="sql")
        st.caption(f"Chi tiết: {exc}")
        st.stop()


bootstrap()

# ------------------------- HELPERS -------------------------

def money(value):
    return f"{int(value):,} đ".replace(",", ".")


def now_vn():
    return datetime.now(VN_TZ)


def parse_ts(value):
    """Chuyển timestamp từ Supabase (UTC) sang giờ Việt Nam."""
    if not value:
        return None
    text = re.sub(r"\.\d+", "", str(value).replace("Z", "+00:00"))
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt.astimezone(VN_TZ)


def fmt_dt(value):
    dt = parse_ts(value)
    return dt.strftime("%d/%m/%Y %H:%M:%S") if dt else str(value or "")


def payment_label(method, status):
    if status == "paid":
        return "Đã thanh toán"
    if method == "qr":
        return "Chờ xác nhận chuyển khoản"
    return "Chưa thanh toán (trả tại quầy)"


def generate_order_code():
    return "MC" + now_vn().strftime("%y%m%d") + uuid.uuid4().hex[:5].upper()


def make_qr_image(amount, order_code):
    """Tạo VietQR khi đã cấu hình tài khoản ngân hàng; nếu chưa thì tạo QR demo."""
    bank_id = get_secret("VIETQR_BANK_ID")
    account_no = get_secret("VIETQR_ACCOUNT_NO")
    account_name = get_secret("VIETQR_ACCOUNT_NAME")
    if bank_id and account_no:
        url = (
            f"https://img.vietqr.io/image/{bank_id}-{account_no}-compact2.png"
            f"?amount={int(amount)}&addInfo={order_code}"
        )
        if account_name:
            url += f"&accountName={quote(account_name)}"
        try:
            response = requests.get(url, timeout=12)
            response.raise_for_status()
            return Image.open(BytesIO(response.content)).convert("RGB"), True
        except Exception:
            pass

    payload = (
        f"THANH TOAN DEMO | {APP_TITLE} | Ma don: {order_code} | "
        f"So tien: {int(amount)} VND. Cau hinh VIETQR_BANK_ID va "
        "VIETQR_ACCOUNT_NO de tao QR chuyen khoan."
    )
    qr = qrcode.QRCode(box_size=7, border=3)
    qr.add_data(payload)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB"), False


# ------------------------- DATABASE (SUPABASE) -------------------------

def clear_cache():
    st.cache_data.clear()


@st.cache_data(ttl=30, show_spinner=False)
def get_categories():
    res = (
        get_supabase().table("categories").select("*")
        .order("sort_order").order("name").execute()
    )
    return res.data or []


@st.cache_data(ttl=30, show_spinner=False)
def get_menu(available_only=False):
    query = get_supabase().table("menu_items").select("*")
    if available_only:
        query = query.eq("is_available", True)
    rows = query.execute().data or []
    cat_by_id = {c["id"]: c for c in get_categories()}

    result = []
    for r in rows:
        cat = cat_by_id.get(r.get("category_id"))
        result.append({
            "id": r["id"],
            "name": r["name"],
            "description": r.get("description") or "",
            "price": int(r["price"]),
            "available": bool(r["is_available"]),
            "category_id": r.get("category_id"),
            "category": cat["name"] if cat else "Khác",
            "_sort": (cat["sort_order"] if cat else 999, r.get("sort_order") or 0, r["name"]),
        })
    result.sort(key=lambda x: x["_sort"])
    for r in result:
        r.pop("_sort")
    return result


def create_order(customer_name, order_type, table_number, items, subtotal,
                 payment_method):
    """Lưu đơn + các dòng món vào Supabase. Trả về mã đơn."""
    sb = get_supabase()
    order = None
    for _ in range(5):  # thử lại nếu trùng mã đơn (rất hiếm)
        try:
            res = sb.table("orders").insert({
                "order_code": generate_order_code(),
                "customer_name": customer_name or None,
                "order_type": order_type,
                "table_number": (table_number or None) if order_type == "dine_in" else None,
                "payment_method": payment_method,
                "payment_status": "unpaid",
                "status": "pending",
                "total_amount": int(subtotal),
            }).execute()
            order = res.data[0]
            break
        except Exception as exc:
            if "23505" in str(exc) or "duplicate" in str(exc).lower():
                continue
            raise
    if not order:
        raise RuntimeError("Không tạo được mã đơn hàng, vui lòng thử lại.")

    try:
        sb.table("order_items").insert([
            {
                "order_id": order["id"],
                "menu_item_id": it["id"],
                "item_name": it["name"],
                "unit_price": int(it["price"]),
                "quantity": int(it["qty"]),
            }
            for it in items
        ]).execute()
    except Exception:
        # Lỗi khi lưu món: xóa đơn rỗng để không để lại dữ liệu rác
        sb.table("orders").delete().eq("id", order["id"]).execute()
        raise
    return order["order_code"]


def get_orders(limit=200, include_items=False):
    select = "*, order_items(*)" if include_items else "*"
    res = (
        get_supabase().table("orders").select(select)
        .order("created_at", desc=True).limit(limit).execute()
    )
    return res.data or []


def get_order_by_code(code):
    res = (
        get_supabase().table("orders").select("*, order_items(*)")
        .eq("order_code", code).limit(1).execute()
    )
    return res.data[0] if res.data else None


def update_order_field(order_id, field, value):
    if field not in {"status", "payment_status"}:
        return
    get_supabase().table("orders").update({field: value}).eq("id", order_id).execute()


def log_chat(session_id, role, content):
    """Lưu lịch sử chat; lỗi lưu không làm hỏng trải nghiệm chat."""
    try:
        get_supabase().table("chat_messages").insert({
            "session_id": session_id, "role": role, "content": content,
        }).execute()
    except Exception:
        pass


def admin_login(username, password):
    res = (
        get_supabase().table("admins").select("password_hash")
        .eq("username", username).limit(1).execute()
    )
    return bool(res.data and verify_password(password, res.data[0]["password_hash"]))


def change_admin_password(username, new_password):
    get_supabase().table("admins").update(
        {"password_hash": hash_password(new_password)}
    ).eq("username", username).execute()


# ------------------------- SESSION STATE -------------------------

if "cart" not in st.session_state:
    st.session_state.cart = {}
if "admin_logged_in" not in st.session_state:
    st.session_state.admin_logged_in = False
if "admin_username" not in st.session_state:
    st.session_state.admin_username = ""
if "last_order" not in st.session_state:
    st.session_state.last_order = None
if "chat_session_id" not in st.session_state:
    st.session_state.chat_session_id = uuid.uuid4().hex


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

def render_order_confirmation(last):
    st.title("✅ Đặt món thành công")
    st.success(f"Mã đơn hàng của bạn: **{last['code']}**")
    st.write(
        f"Hình thức: **{ORDER_TYPE_LABELS[last['order_type']]}** · "
        f"Tổng tiền: **{money(last['total'])}**"
    )
    st.caption("Hãy lưu lại mã đơn để tra cứu trạng thái ở mục Tra cứu đơn hàng.")

    if last["payment_method"] == "qr":
        qr_img, is_real_vietqr = make_qr_image(last["total"], last["code"])
        st.image(qr_img, width=260, caption="Quét mã QR để thanh toán")
        if is_real_vietqr:
            st.success("Đây là mã VietQR theo thông tin tài khoản cửa hàng đã cấu hình.")
        else:
            st.warning(
                "Đây là QR hướng dẫn DEMO, chưa phải QR chuyển khoản ngân hàng. "
                "Admin cần cấu hình tài khoản VietQR trong Secrets."
            )
        st.write(f"Nội dung chuyển khoản: **{last['code']}**")
        st.write(f"Số tiền: **{money(last['total'])}**")
    else:
        st.info("Vui lòng thanh toán tại quầy. Nhân viên có thể tra cứu đơn bằng mã đơn.")

    if st.button("Đặt thêm món", type="primary"):
        st.session_state.last_order = None
        st.rerun()


def render_ordering():
    if st.session_state.last_order:
        render_order_confirmation(st.session_state.last_order)
        return

    st.title("🍜 Menu & Đặt món")
    st.write("Chọn món, số lượng và hình thức nhận món. Không cần tạo tài khoản.")

    menu_rows = get_menu(available_only=True)
    if not menu_rows:
        st.info("Hiện chưa có món nào đang được bán.")
        return

    categories = ["Tất cả"] + [
        c for c in dict.fromkeys(row["category"] for row in menu_rows)
    ]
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
            list(ORDER_TYPE_LABELS),
            format_func=ORDER_TYPE_LABELS.get,
            horizontal=True,
        )
        table_number = st.text_input("Số bàn (nếu đã có)")
        payment_method = st.radio(
            "Phương thức thanh toán",
            list(PAYMENT_METHOD_LABELS),
            format_func=PAYMENT_METHOD_LABELS.get,
            horizontal=True,
        )
        submitted = st.form_submit_button(
            "Xác nhận đặt món",
            type="primary",
            width="stretch",
        )

    if submitted:
        try:
            order_code = create_order(
                customer_name.strip(), order_type, table_number.strip(),
                cart_items, subtotal, payment_method,
            )
        except Exception as exc:
            st.error(f"Không thể tạo đơn hàng, vui lòng thử lại. (Chi tiết: {str(exc)[:200]})")
            return
        st.session_state.last_order = {
            "code": order_code,
            "total": subtotal,
            "payment_method": payment_method,
            "order_type": order_type,
        }
        st.session_state.cart = {}
        st.rerun()


# ------------------------- CUSTOMER / STAFF: ORDER LOOKUP -------------------------

def render_order_lookup():
    st.title("🔎 Tra cứu đơn hàng")
    with st.form("lookup_form"):
        code = st.text_input("Nhập mã đơn hàng", placeholder="Ví dụ: MC261219ABCDE")
        searched = st.form_submit_button("Tra cứu", type="primary")
    if not searched:
        return
    if not code.strip():
        st.warning("Vui lòng nhập mã đơn hàng.")
        return

    try:
        order = get_order_by_code(code.strip().upper())
    except Exception as exc:
        st.error(f"Không thể tra cứu lúc này. (Chi tiết: {str(exc)[:200]})")
        return
    if not order:
        st.error("Không tìm thấy đơn hàng. Vui lòng kiểm tra lại mã đơn.")
        return

    st.success(f"Đơn hàng {order['order_code']}")
    c1, c2, c3 = st.columns(3)
    c1.metric("Tổng tiền", money(order["total_amount"]))
    c2.metric("Trạng thái đơn", ORDER_STATUS_LABELS.get(order["status"], order["status"]))
    c3.metric("Thanh toán", payment_label(order["payment_method"], order["payment_status"]))
    st.write(f"**Thời gian:** {fmt_dt(order['created_at'])}")
    st.write(f"**Hình thức:** {ORDER_TYPE_LABELS.get(order['order_type'], order['order_type'])}")
    if order.get("table_number"):
        st.write(f"**Số bàn:** {order['table_number']}")
    st.write("**Chi tiết món:**")
    for item in order.get("order_items") or []:
        st.write(
            f"- {item['item_name']} × {item['quantity']} — {money(item['line_total'])}"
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

    # ---------- Tổng quan ----------
    with tab_dashboard:
        orders = get_orders(limit=1000)
        today = now_vn().date()
        today_orders = [
            o for o in orders
            if parse_ts(o["created_at"]) and parse_ts(o["created_at"]).date() == today
        ]
        revenue = sum(o["total_amount"] for o in today_orders if o["status"] != "cancelled")
        a, b, c = st.columns(3)
        a.metric("Đơn hàng hôm nay", len(today_orders))
        b.metric("Doanh thu hôm nay (không tính đơn hủy)", money(revenue))
        c.metric("Tổng đơn trong hệ thống", len(orders))
        st.subheader("Đơn hàng mới nhất")
        if orders:
            data = [{
                "Mã đơn": o["order_code"],
                "Thời gian": fmt_dt(o["created_at"]),
                "Khách hàng": o["customer_name"] or "Khách lẻ",
                "Hình thức": ORDER_TYPE_LABELS.get(o["order_type"], o["order_type"]),
                "Tổng tiền": money(o["total_amount"]),
                "Thanh toán": payment_label(o["payment_method"], o["payment_status"]),
                "Trạng thái": ORDER_STATUS_LABELS.get(o["status"], o["status"]),
            } for o in orders[:15]]
            st.dataframe(data, width="stretch", hide_index=True)
        else:
            st.info("Chưa có đơn hàng.")

    # ---------- Menu ----------
    with tab_menu:
        categories = get_categories()
        cat_names = [c["name"] for c in categories]
        cat_id_by_name = {c["name"]: c["id"] for c in categories}

        st.subheader("Danh sách món ăn và đồ uống")
        rows = get_menu()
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
            if selected and cat_names:
                st.markdown("---")
                st.markdown(f"**Cập nhật món: {selected['name']}**")
                with st.form(f"edit_menu_{edit_id}"):
                    name = st.text_input("Tên món", value=selected["name"])
                    category = st.selectbox(
                        "Danh mục", cat_names,
                        index=cat_names.index(selected["category"])
                        if selected["category"] in cat_names else 0,
                    )
                    description = st.text_input("Mô tả", value=selected["description"])
                    price = st.number_input(
                        "Giá bán (VND)", min_value=0, max_value=10000000,
                        value=int(selected["price"]), step=1000,
                    )
                    available = st.checkbox("Đang bán", value=bool(selected["available"]))
                    save = st.form_submit_button("Lưu thay đổi", type="primary")
                if save:
                    if not name.strip():
                        st.error("Tên món không được để trống.")
                    else:
                        try:
                            get_supabase().table("menu_items").update({
                                "name": name.strip(),
                                "category_id": cat_id_by_name[category],
                                "description": description.strip(),
                                "price": int(price),
                                "is_available": bool(available),
                            }).eq("id", edit_id).execute()
                        except Exception as exc:
                            st.error(f"Không lưu được (tên món có thể bị trùng). {str(exc)[:160]}")
                        else:
                            clear_cache()
                            st.session_state.pop("edit_menu_id", None)
                            st.success("Đã cập nhật món ăn / giá bán.")
                            st.rerun()

        st.divider()
        st.subheader("Thêm món mới")
        if not cat_names:
            st.info("Hãy thêm danh mục ở bên dưới trước khi thêm món.")
        else:
            with st.form("add_menu_form", clear_on_submit=True):
                new_name = st.text_input("Tên món mới")
                new_category = st.selectbox("Danh mục món mới", cat_names)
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
                    try:
                        get_supabase().table("menu_items").insert({
                            "name": new_name.strip(),
                            "category_id": cat_id_by_name[new_category],
                            "description": new_description.strip(),
                            "price": int(new_price),
                            "is_available": True,
                        }).execute()
                    except Exception as exc:
                        st.error(f"Không thêm được (tên món có thể đã tồn tại). {str(exc)[:160]}")
                    else:
                        clear_cache()
                        st.success("Đã thêm món mới.")
                        st.rerun()

        with st.expander("Thêm danh mục mới"):
            with st.form("add_category_form", clear_on_submit=True):
                new_cat = st.text_input("Tên danh mục")
                add_cat = st.form_submit_button("Thêm danh mục")
            if add_cat:
                if not new_cat.strip():
                    st.error("Vui lòng nhập tên danh mục.")
                else:
                    try:
                        next_order = max([c["sort_order"] for c in categories], default=0) + 1
                        get_supabase().table("categories").insert({
                            "name": new_cat.strip(), "sort_order": next_order,
                        }).execute()
                    except Exception as exc:
                        st.error(f"Không thêm được (danh mục có thể đã tồn tại). {str(exc)[:160]}")
                    else:
                        clear_cache()
                        st.success("Đã thêm danh mục.")
                        st.rerun()

    # ---------- Đơn hàng ----------
    with tab_orders:
        st.subheader("Quản lý đơn hàng")
        orders = get_orders(limit=100, include_items=True)
        if not orders:
            st.info("Chưa có đơn hàng.")
        else:
            status_codes = list(ORDER_STATUS_LABELS)
            pay_codes = list(PAYMENT_STATUS_LABELS)
            for order in orders:
                with st.expander(
                    f"{order['order_code']} · {fmt_dt(order['created_at'])} · "
                    f"{money(order['total_amount'])} · "
                    f"{ORDER_STATUS_LABELS.get(order['status'], order['status'])}"
                ):
                    st.write(f"Khách hàng: {order['customer_name'] or 'Khách lẻ'}")
                    st.write(f"Hình thức: {ORDER_TYPE_LABELS.get(order['order_type'], order['order_type'])}")
                    if order.get("table_number"):
                        st.write(f"Số bàn: {order['table_number']}")
                    for item in order.get("order_items") or []:
                        st.write(
                            f"- {item['item_name']} × {item['quantity']} — "
                            f"{money(item['line_total'])}"
                        )
                    st.write(
                        "Phương thức: "
                        f"{PAYMENT_METHOD_LABELS.get(order['payment_method'], order['payment_method'])}"
                    )
                    col1, col2 = st.columns(2)
                    with col1:
                        new_status = st.selectbox(
                            "Trạng thái đơn",
                            status_codes,
                            index=status_codes.index(order["status"]),
                            format_func=ORDER_STATUS_LABELS.get,
                            key=f"os_{order['id']}",
                        )
                        if st.button("Cập nhật đơn", key=f"save_os_{order['id']}"):
                            update_order_field(order["id"], "status", new_status)
                            st.success("Đã cập nhật trạng thái đơn.")
                            st.rerun()
                    with col2:
                        new_payment = st.selectbox(
                            "Trạng thái thanh toán",
                            pay_codes,
                            index=pay_codes.index(order["payment_status"]),
                            format_func=PAYMENT_STATUS_LABELS.get,
                            key=f"ps_{order['id']}",
                        )
                        if st.button("Cập nhật thanh toán", key=f"save_ps_{order['id']}"):
                            update_order_field(order["id"], "payment_status", new_payment)
                            st.success("Đã cập nhật thanh toán.")
                            st.rerun()

    # ---------- Bảo mật ----------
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

    # ---------- Cấu hình QR ----------
    with tab_settings:
        st.subheader("Cấu hình VietQR")
        st.write(
            "Để tạo QR chuyển khoản thật, thêm các khóa sau vào **Secrets** của app "
            "(Streamlit Cloud: Manage app → Settings → Secrets)."
        )
        st.code(
            'VIETQR_BANK_ID = "MB"\n'
            'VIETQR_ACCOUNT_NO = "0123456789"\n'
            'VIETQR_ACCOUNT_NAME = "NGUYEN VAN A"',
            language="toml",
        )
        st.caption(
            "Ví dụ minh họa. Hãy thay bằng mã ngân hàng và tài khoản nhận tiền của cửa hàng."
        )
        if get_secret("VIETQR_BANK_ID") and get_secret("VIETQR_ACCOUNT_NO"):
            st.success("Đã cấu hình VietQR.")
        else:
            st.info("Chưa cấu hình VietQR, app đang dùng QR demo.")


# ------------------------- AI CHATBOT -------------------------

def chatbot_answer(question, menu_rows, history=None):
    """Dùng OpenAI khi có OPENAI_API_KEY; nếu không thì trả lời theo từ khóa."""
    api_key = get_secret("OPENAI_API_KEY")
    menu_text = "\n".join(
        f"- {m['name']}: {money(m['price'])} ({m['category']})"
        for m in menu_rows
    )
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            messages = [{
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
            }]
            for m in (history or [])[-6:]:
                messages.append({"role": m["role"], "content": m["content"]})
            messages.append({"role": "user", "content": question})
            response = client.chat.completions.create(
                model=get_secret("OPENAI_MODEL", "gpt-4o-mini"),
                messages=messages,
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


GREETING = {"role": "assistant", "content": "Xin chào! Mình có thể giúp gì cho bạn hôm nay? 😊"}


def render_chatbot():
    st.title("💬 Chatbot AI hỗ trợ khách hàng")
    st.caption("Hỏi về menu, giá cả, đặt món và thanh toán.")
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = [dict(GREETING)]

    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Nhập câu hỏi của bạn...")
    if prompt:
        history = list(st.session_state.chat_history)
        with st.spinner("Đang trả lời..."):
            answer = chatbot_answer(prompt, get_menu(available_only=True), history)
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        st.session_state.chat_history.append({"role": "assistant", "content": answer})
        sid = st.session_state.chat_session_id
        log_chat(sid, "user", prompt)
        log_chat(sid, "assistant", answer)
        st.rerun()

    if st.button("Xóa hội thoại"):
        st.session_state.chat_history = [dict(GREETING)]
        st.session_state.chat_session_id = uuid.uuid4().hex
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
