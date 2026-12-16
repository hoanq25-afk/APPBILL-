app.py
============================================================
CPA BANK SAVINGS CALCULATOR
Streamlit + Pandas + Google Gemini API
============================================================

import os import calendar from datetime import date, timedelta

import pandas as pd import streamlit as st

============================================================
1. CẤU HÌNH ỨNG DỤNG
============================================================

st.set_page_config( page_title="CPA Bank Savings Calculator", page_icon="🏦", layout="wide", initial_sidebar_state="expanded", )

APP_VERSION = "2.0.0" GEMINI_MODEL = "gemini-3.5-flash-lite"

============================================================
2. GEMINI API
============================================================

def get_secret(name: str) -> str: """Đọc API key từ Streamlit Secrets hoặc Environment.""" try: value = st.secrets.get(name, "") if value: return str(value).strip() except Exception: pass

return os.getenv(name, "").strip()


def get_api_key() -> str: """Hỗ trợ cả hai tên biến API key.""" return get_secret("GOOGLE_API_KEY") or get_secret("GEMINI_API_KEY")

@st.cache_resource def get_ai_client(api_key: str): """Tạo Gemini client và tái sử dụng kết nối.""" from google import genai

return genai.Client(api_key=api_key)


def goi_gemini_chatbot(messages: list, context: str) -> str: """Gọi Gemini với dữ liệu sổ tiết kiệm hiện tại."""

api_key = get_api_key()

if not api_key:
    raise ValueError(
        "Chưa cấu hình GOOGLE_API_KEY hoặc GEMINI_API_KEY."
    )

client = get_ai_client(api_key)

from google.genai import types

system_prompt = f"""


Bạn là trợ lý tư vấn tài chính cá nhân và kế toán CPA tại Việt Nam.

NHIỆM VỤ:

Phân tích các phương án tiết kiệm.
Giải thích cách tính lãi đơn và lãi kép.
Phân tích hiệu quả tài chính.
Giải thích quy định về rút tiền gửi trước hạn.
Hỗ trợ khách hàng đọc và hiểu bảng tính lãi.

NGUYÊN TẮC:

Trả lời bằng tiếng Việt.
Chính xác, ngắn gọn, có số liệu minh họa.
Ưu tiên sử dụng số liệu thực tế bên dưới.
Không tự ý thay đổi số liệu đầu vào.
Phân biệt rõ dữ liệu giả định và dữ liệu thực tế.
Không khẳng định mọi ngân hàng có cùng chính sách.
Không đưa ra cam kết lợi nhuận.
Khi chưa đủ thông tin, hãy nêu rõ giả định.
Không tự nhận là nhân viên hoặc đại diện ngân hàng.

LƯU Ý: Các kết quả của ứng dụng là kết quả mô phỏng. Điều kiện thực tế phụ thuộc hợp đồng tiền gửi và ngân hàng.

DỮ LIỆU SỔ TIẾT KIỆM: {context} """

contents = []

for msg in messages[-20:]:
    contents.append(
        types.Content(
            role="user" if msg["role"] == "user" else "model",
            parts=[
                types.Part.from_text(text=msg["content"])
            ],
        )
    )

response = client.models.generate_content(
    model=GEMINI_MODEL,
    contents=contents,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0.3,
        max_output_tokens=4096,
    ),
)

if not response.text:
    raise RuntimeError("Gemini không trả về nội dung.")

return response.text

============================================================
3. HÀM ĐỌC SỐ TIỀN BẰNG CHỮ
============================================================

CHU_SO = [ "không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín" ]

HANG = [ "", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ" ]

def doc_ba_so(n: int, co_hang_truoc: bool = False) -> str:

tram = n // 100
chuc = (n % 100) // 10
don_vi = n % 10

if n == 0:
    return ""

ket_qua = []

if tram > 0 or co_hang_truoc:
    ket_qua.append(f"{CHU_SO[tram]} trăm")

if chuc == 0 and don_vi > 0 and (
    tram > 0 or co_hang_truoc
):
    ket_qua.append("lẻ")

elif chuc == 1:
    ket_qua.append("mười")

elif chuc > 1:
    ket_qua.append(f"{CHU_SO[chuc]} mươi")

if don_vi == 1:
    if chuc > 1:
        ket_qua.append("mốt")
    else:
        ket_qua.append("một")

elif don_vi == 5:
    if chuc >= 1:
        ket_qua.append("lăm")
    else:
        ket_qua.append("năm")

elif don_vi > 0:
    ket_qua.append(CHU_SO[don_vi])

return " ".join(ket_qua)


def so_tien_bang_chu(so_tien: float) -> str:

n = int(round(so_tien))

if n == 0:
    return "Không đồng"

if n < 0:
    return "Âm " + so_tien_bang_chu(-n).lower()

nhom = []

while n > 0:
    nhom.append(n % 1000)
    n //= 1000

ket_qua = []

for i in range(len(nhom) - 1, -1, -1):

    gia_tri = nhom[i]

    if gia_tri == 0:
        continue

    chuoi = doc_ba_so(
        gia_tri,
        co_hang_truoc=(i < len(nhom) - 1)
    )

    ten_hang = HANG[i] if i < len(HANG) else ""

    if ten_hang:
        ket_qua.append(f"{chuoi} {ten_hang}")
    else:
        ket_qua.append(chuoi)

result = " ".join(ket_qua).strip()

return result[0].upper() + result[1:] + " đồng"


def format_vnd(amount: float) -> str: return f"{amount:,.0f} VNĐ"

============================================================
4. HÀM NGÀY THÁNG VÀ TÍNH LÃI
============================================================

def cong_thang(ngay: date, so_thang: int) -> date: """ Cộng tháng và xử lý ngày cuối tháng. Ví dụ: 31/01 + 1 tháng = 28/02 hoặc 29/02. """

month_index = ngay.month - 1 + so_thang

year = ngay.year + month_index // 12
month = month_index % 12 + 1

day = min(
    ngay.day,
    calendar.monthrange(year, month)[1]
)

return date(year, month, day)


def tinh_lai_don( goc: float, lai_suat_nam: float, so_ngay: int ) -> float:

if so_ngay <= 0:
    return 0.0

return (
    goc
    * (lai_suat_nam / 100)
    * (so_ngay / 365)
)


def tinh_lai_co_ky_han( goc: float, ngay_gui: date, ngay_rut: date, ky_han_thang: int, lai_suat_ky_han: float, lai_suat_kkh: float, phuong_thuc: str, ): """ Mô phỏng tính lãi theo chu kỳ tiền gửi.

- Rút trước hạn kỳ đầu: áp dụng lãi KKH cho toàn bộ
  số tiền rút trong mô hình rút toàn bộ.
- Đủ kỳ: tính lãi kỳ hạn.
- Tái tục: tiếp tục chu kỳ mới.
- Lãi kép: nhập lãi vào gốc.
- Lãi đơn: không nhập lãi vào gốc.
- Ngày lẻ sau tái tục: mô phỏng hưởng lãi KKH.

Lưu ý: Cần đối chiếu điều khoản tái tục của từng ngân hàng.
"""

if ngay_rut <= ngay_gui:
    raise ValueError("Ngày rút phải sau ngày gửi.")

if ky_han_thang <= 0:
    raise ValueError("Kỳ hạn phải lớn hơn 0.")

ngay_dao_han_dau = cong_thang(
    ngay_gui,
    ky_han_thang
)

tong_ngay = (ngay_rut - ngay_gui).days

bang_ke = []

tong_lai = 0.0
goc_hien_tai = float(goc)

# ------------------------------------------
# RÚT TRƯỚC HẠN KỲ ĐẦU TIÊN
# ------------------------------------------

if ngay_rut < ngay_dao_han_dau:

    lai = tinh_lai_don(
        goc,
        lai_suat_kkh,
        tong_ngay
    )

    bang_ke.append({
        "Chu kỳ": "Rút trước hạn",
        "Từ ngày": ngay_gui.strftime("%d/%m/%Y"),
        "Đến ngày": ngay_rut.strftime("%d/%m/%Y"),
        "Số ngày": tong_ngay,
        "Gốc tính lãi": goc,
        "Lãi suất (%/năm)": lai_suat_kkh,
        "Tiền lãi": lai,
        "Tổng cuối kỳ": goc + lai,
    })

    return {
        "trang_thai": "RUT_TRUOC_HAN",
        "ngay_dao_han_dau": ngay_dao_han_dau,
        "tong_lai": lai,
        "tong_nhan": goc + lai,
        "so_ngay": tong_ngay,
        "bang_ke": pd.DataFrame(bang_ke),
    }

# ------------------------------------------
# ĐỦ HẠN HOẶC TÁI TỤC
# ------------------------------------------

ngay_bd = ngay_gui
chu_ky = 1

while True:

    ngay_kt = cong_thang(
        ngay_bd,
        ky_han_thang
    )

    if ngay_kt <= ngay_rut:

        so_ngay = (ngay_kt - ngay_bd).days

        lai_ky = tinh_lai_don(
            goc_hien_tai,
            lai_suat_ky_han,
            so_ngay
        )

        tong_lai += lai_ky

        tong_cuoi_ky = goc_hien_tai + lai_ky

        bang_ke.append({
            "Chu kỳ": f"Kỳ {chu_ky} - Đủ hạn",
            "Từ ngày": ngay_bd.strftime("%d/%m/%Y"),
            "Đến ngày": ngay_kt.strftime("%d/%m/%Y"),
            "Số ngày": so_ngay,
            "Gốc tính lãi": goc_hien_tai,
            "Lãi suất (%/năm)": lai_suat_ky_han,
            "Tiền lãi": lai_ky,
            "Tổng cuối kỳ": tong_cuoi_ky,
        })

        if phuong_thuc == "Lãi kép":
            goc_hien_tai += lai_ky

        ngay_bd = ngay_kt
        chu_ky += 1

        if ngay_bd == ngay_rut:
            break

    else:

        so_ngay_le = (ngay_rut - ngay_bd).days

        if so_ngay_le > 0:

            lai_le = tinh_lai_don(
                goc_hien_tai,
                lai_suat_kkh,
                so_ngay_le
            )

            tong_lai += lai_le

            bang_ke.append({
                "Chu kỳ": f"Kỳ {chu_ky} - Ngày lẻ",
                "Từ ngày": ngay_bd.strftime("%d/%m/%Y"),
                "Đến ngày": ngay_rut.strftime("%d/%m/%Y"),
                "Số ngày": so_ngay_le,
                "Gốc tính lãi": goc_hien_tai,
                "Lãi suất (%/năm)": lai_suat_kkh,
                "Tiền lãi": lai_le,
                "Tổng cuối kỳ": goc_hien_tai + lai_le,
            })

        break

trang_thai = (
    "DUNG_HAN"
    if ngay_rut == ngay_dao_han_dau
    else "TAI_TUC"
)

return {
    "trang_thai": trang_thai,
    "ngay_dao_han_dau": ngay_dao_han_dau,
    "tong_lai": tong_lai,
    "tong_nhan": goc + tong_lai,
    "so_ngay": tong_ngay,
    "bang_ke": pd.DataFrame(bang_ke),
}

============================================================
5. GIAO DIỆN
============================================================

st.markdown( """ <style> .main-title { font-size: 30px; font-weight: 800; color: #14532d; }

.sub-title {
    color: #64748b;
    font-size: 14px;
}

div[data-testid="stMetric"] {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    padding: 15px;
    border-radius: 12px;
}

.stButton button {
    border-radius: 9px;
    font-weight: 600;
}

</style>
""",
unsafe_allow_html=True


)

st.markdown( '<div class="main-title">🏦 CPA BANK SAVINGS CALCULATOR</div>', unsafe_allow_html=True )

st.markdown( '<div class="sub-title">' 'Công cụ tính lãi tiền gửi, phân tích tài chính và tư vấn CPA' '</div>', unsafe_allow_html=True )

st.divider()

============================================================
6. SIDEBAR - THÔNG TIN TIỀN GỬI
============================================================

with st.sidebar:

st.header("1. Thông tin tiền gửi")

so_tien_gui = st.number_input(
    "Số tiền gửi (VNĐ)",
    min_value=1_000_000,
    max_value=100_000_000_000,
    value=500_000_000,
    step=10_000_000,
    format="%d"
)

chu_tien_tu_dong = so_tien_bang_chu(
    so_tien_gui
)

st.info(
    f"**Bằng chữ:**\n\n{chu_tien_tu_dong}"
)

chu_tien_nhap = st.text_area(
    "Xác nhận số tiền bằng chữ",
    value=chu_tien_tu_dong,
    height=80
)

if (
    chu_tien_nhap.strip().lower()
    != chu_tien_tu_dong.strip().lower()
):
    st.warning(
        "Số tiền bằng chữ không khớp số tiền bằng số."
    )
else:
    st.success("Số tiền bằng chữ đã khớp.")

st.divider()

st.header("2. Hình thức gửi")

loai_gui = st.radio(
    "Loại tiền gửi",
    [
        "Tiết kiệm có kỳ hạn",
        "Tiết kiệm không kỳ hạn"
    ]
)

ngay_gui = st.date_input(
    "Ngày gửi tiền",
    value=date.today()
)

if loai_gui == "Tiết kiệm có kỳ hạn":

    ky_han = st.selectbox(
        "Kỳ hạn (tháng)",
        [1, 2, 3, 6, 9, 12, 18, 24, 36],
        index=5
    )

    phuong_thuc = st.radio(
        "Phương thức tính lãi",
        [
            "Lãi đơn",
            "Lãi kép"
        ]
    )

    lai_suat_ky_han = st.number_input(
        "Lãi suất có kỳ hạn (%/năm)",
        min_value=0.0,
        max_value=25.0,
        value=6.0,
        step=0.1,
        format="%.2f"
    )

    ngay_dao_han = cong_thang(
        ngay_gui,
        ky_han
    )

else:

    ky_han = 0
    phuong_thuc = "Lãi đơn"
    lai_suat_ky_han = 0.0
    ngay_dao_han = ngay_gui + timedelta(days=90)

lai_suat_kkh = st.number_input(
    "Lãi suất không kỳ hạn (%/năm)",
    min_value=0.0,
    max_value=5.0,
    value=0.2,
    step=0.05,
    format="%.2f"
)

ngay_rut = st.date_input(
    "Ngày dự kiến rút tiền",
    value=ngay_dao_han,
    min_value=ngay_gui + timedelta(days=1)
)

if ngay_rut <= ngay_gui:
    st.error("Ngày rút phải sau ngày gửi.")

st.divider()

st.header("3. Trợ lý Gemini AI")

if get_api_key():

    st.success(
        f"Đã cấu hình Gemini: {GEMINI_MODEL}"
    )

else:

    st.warning(
        "Chưa cấu hình API key Gemini."
    )

if st.button(
    "🗑️ Xóa lịch sử trò chuyện",
    use_container_width=True
):

    st.session_state.chat_messages = []
    st.rerun()

============================================================
7. KIỂM TRA DỮ LIỆU ĐẦU VÀO
============================================================

if ngay_rut <= ngay_gui:

st.error("Ngày rút phải sau ngày gửi.")
st.stop()

============================================================
8. TÍNH TOÁN CHÍNH
============================================================

so_ngay_gui = (ngay_rut - ngay_gui).days

ai_context_lines = [ f"Loại tiền gửi: {loai_gui}", f"Số tiền gốc: {format_vnd(so_tien_gui)}", f"Số tiền bằng chữ: {chu_tien_tu_dong}", f"Ngày gửi: {ngay_gui.strftime('%d/%m/%Y')}", f"Ngày rút: {ngay_rut.strftime('%d/%m/%Y')}", f"Số ngày gửi: {so_ngay_gui}", f"Lãi suất không kỳ hạn: {lai_suat_kkh:.2f}%/năm", ]

============================================================
9. TIẾT KIỆM KHÔNG KỲ HẠN
============================================================

if loai_gui == "Tiết kiệm không kỳ hạn":

tien_lai = tinh_lai_don(
    so_tien_gui,
    lai_suat_kkh,
    so_ngay_gui
)

tong_nhan = so_tien_gui + tien_lai

ai_context_lines.extend([
    f"Tiền lãi: {format_vnd(tien_lai)}",
    f"Tổng nhận: {format_vnd(tong_nhan)}",
])

st.subheader(
    "📊 Kết quả tiết kiệm không kỳ hạn"
)

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "Tiền gốc",
    format_vnd(so_tien_gui)
)

c2.metric(
    "Tiền lãi",
    format_vnd(tien_lai)
)

c3.metric(
    "Tổng nhận",
    format_vnd(tong_nhan)
)

c4.metric(
    "Số ngày gửi",
    f"{so_ngay_gui} ngày"
)

st.write(
    "**Tiền gốc bằng chữ:**",
    chu_tien_tu_dong
)

st.write(
    "**Tổng nhận bằng chữ:**",
    so_tien_bang_chu(tong_nhan)
)

st.info(
    f"""
    Tiền gửi không kỳ hạn được mô phỏng với lãi suất
    {lai_suat_kkh:.2f}%/năm trên cơ sở 365 ngày.
    Ngày dự kiến rút: {ngay_rut.strftime('%d/%m/%Y')}.
    """
)

============================================================
10. TIẾT KIỆM CÓ KỲ HẠN
============================================================

else:

ket_qua = tinh_lai_co_ky_han(
    goc=so_tien_gui,
    ngay_gui=ngay_gui,
    ngay_rut=ngay_rut,
    ky_han_thang=ky_han,
    lai_suat_ky_han=lai_suat_ky_han,
    lai_suat_kkh=lai_suat_kkh,
    phuong_thuc=phuong_thuc,
)

ngay_dao_han_dau = ket_qua[
    "ngay_dao_han_dau"
]

ai_context_lines.extend([
    f"Kỳ hạn: {ky_han} tháng",
    f"Đáo hạn đầu tiên: {ngay_dao_han_dau}",
    f"Phương thức: {phuong_thuc}",
    f"Lãi suất kỳ hạn: {lai_suat_ky_han:.2f}%",
    f"Trạng thái: {ket_qua['trang_thai']}",
    f"Tổng lãi: {format_vnd(ket_qua['tong_lai'])}",
    f"Tổng nhận: {format_vnd(ket_qua['tong_nhan'])}",
])

st.subheader(
    "📊 Tổng hợp kết quả tiền gửi"
)

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "Tiền gốc ban đầu",
    format_vnd(so_tien_gui)
)

c2.metric(
    "Tổng tiền lãi",
    format_vnd(ket_qua["tong_lai"])
)

c3.metric(
    "Tổng gốc + lãi",
    format_vnd(ket_qua["tong_nhan"])
)

c4.metric(
    "Số ngày thực gửi",
    f"{so_ngay_gui} ngày"
)

d1, d2, d3 = st.columns(3)

d1.write(
    f"**Ngày gửi:** {ngay_gui.strftime('%d/%m/%Y')}"
)

d2.write(
    f"**Đáo hạn kỳ đầu:** "
    f"{ngay_dao_han_dau.strftime('%d/%m/%Y')}"
)

d3.write(
    f"**Ngày rút:** {ngay_rut.strftime('%d/%m/%Y')}"
)

st.markdown(
    f"""
    - **Gốc bằng chữ:** {chu_tien_tu_dong}
    - **Tổng nhận bằng chữ:** {so_tien_bang_chu(ket_qua['tong_nhan'])}
    """
)

# ------------------------------------------
# BẢNG KÊ CHI TIẾT
# ------------------------------------------

st.subheader(
    "📑 Bảng kê chi tiết tính lãi"
)

df_display = ket_qua["bang_ke"].copy()

for col in [
    "Gốc tính lãi",
    "Tiền lãi",
    "Tổng cuối kỳ"
]:

    df_display[col] = df_display[col].apply(
        format_vnd
    )

df_display["Lãi suất (%/năm)"] = (
    df_display["Lãi suất (%/năm)"].apply(
        lambda x: f"{x:.2f}%"
    )
)

st.dataframe(
    df_display,
    use_container_width=True,
    hide_index=True
)

# ------------------------------------------
# RÚT TRƯỚC HẠN
# ------------------------------------------

if ket_qua["trang_thai"] == "RUT_TRUOC_HAN":

    st.divider()

    st.error(
        f"""
        ⚠️ RÚT TRƯỚC HẠN

        Ngày rút sớm hơn ngày đáo hạn
        { (ngay_dao_han_dau - ngay_rut).days } ngày.
        """
    )

    so_ngay_du_han = (
        ngay_dao_han_dau - ngay_gui
    ).days

    so_ngay_con_lai = (
        ngay_dao_han_dau - ngay_rut
    ).days

    lai_neu_giu_den_han = tinh_lai_don(
        so_tien_gui,
        lai_suat_ky_han,
        so_ngay_du_han
    )

    lai_bi_mat = (
        lai_neu_giu_den_han
        - ket_qua["tong_lai"]
    )

    st.subheader(
        "⚖️ Quy định rút tiền trước hạn"
    )

    st.markdown(
        f"""
        Theo quy định về rút trước hạn tiền gửi:

        1. **Rút toàn bộ:** Mô hình tính lãi không kỳ hạn
           cho toàn bộ số tiền trong thời gian thực gửi.
           Tiền lãi ước tính: **{format_vnd(ket_qua['tong_lai'])}**.

        2. **Rút một phần:** Nếu sản phẩm và ngân hàng
           hỗ trợ, phần rút trước hạn có thể áp dụng lãi
           không kỳ hạn; phần tiền gửi còn lại được áp dụng
           theo thỏa thuận tiền gửi và quy định hiện hành.

        3. **Giữ đến đáo hạn:** Lãi ước tính theo lãi suất
           kỳ hạn: **{format_vnd(lai_neu_giu_den_han)}**.

        Chênh lệch giữa phương án giữ đến hạn và tất toán
        theo mô hình: **{format_vnd(lai_bi_mat)}**.
        """
    )

    # ======================================
    # 11. PHÂN TÍCH CPA
    # ======================================

    st.divider()

    st.subheader(
        "💡 Phân tích CPA: Tất toán, rút một phần hay vay cầm cố"
    )

    col_a, col_b = st.columns(2)

    with col_a:

        so_tien_can_dung = st.number_input(
            "Số tiền khách hàng cần sử dụng (VNĐ)",
            min_value=1_000_000,
            max_value=int(so_tien_gui),
            value=min(
                100_000_000,
                int(so_tien_gui)
            ),
            step=10_000_000,
            format="%d"
        )

    with col_b:

        bien_do_vay = st.number_input(
            "Biên độ lãi vay (+%/năm)",
            min_value=0.0,
            max_value=8.0,
            value=2.0,
            step=0.25
        )

    lai_suat_vay = (
        lai_suat_ky_han + bien_do_vay
    )

    phan_con_lai = (
        so_tien_gui - so_tien_can_dung
    )

    # PA1: Tất toán toàn bộ
    lai_pa1 = ket_qua["tong_lai"]

    # PA2: Rút một phần
    lai_rut_mot_phan = tinh_lai_don(
        so_tien_can_dung,
        lai_suat_kkh,
        so_ngay_gui
    )

    lai_giu_phan_con_lai = tinh_lai_don(
        phan_con_lai,
        lai_suat_ky_han,
        so_ngay_du_han
    )

    lai_pa2 = (
        lai_rut_mot_phan
        + lai_giu_phan_con_lai
    )

    # PA3: Vay cầm cố
    lai_vay = tinh_lai_don(
        so_tien_can_dung,
        lai_suat_vay,
        so_ngay_con_lai
    )

    lai_pa3 = (
        lai_neu_giu_den_han
        - lai_vay
    )

    df_compare = pd.DataFrame([
        {
            "Phương án": "1. Tất toán toàn bộ",
            "Lãi tiết kiệm": format_vnd(lai_pa1),
            "Chi phí vay": format_vnd(0),
            "Lợi ích ròng": format_vnd(lai_pa1),
        },
        {
            "Phương án": "2. Rút một phần",
            "Lãi tiết kiệm": format_vnd(lai_pa2),
            "Chi phí vay": format_vnd(0),
            "Lợi ích ròng": format_vnd(lai_pa2),
        },
        {
            "Phương án": "3. Vay cầm cố sổ",
            "Lãi tiết kiệm": format_vnd(lai_neu_giu_den_han),
            "Chi phí vay": format_vnd(lai_vay),
            "Lợi ích ròng": format_vnd(lai_pa3),
        },
    ])

    st.dataframe(
        df_compare,
        use_container_width=True,
        hide_index=True
    )

    ket_qua_pa = {
        "Tất toán toàn bộ": lai_pa1,
        "Rút một phần": lai_pa2,
        "Vay cầm cố sổ": lai_pa3,
    }

    pa_toi_uu = max(
        ket_qua_pa,
        key=ket_qua_pa.get
    )

    chenhlech = (
        ket_qua_pa[pa_toi_uu] - lai_pa1
    )

    st.markdown(
        f"""
        ### 🏆 Kết quả phân tích

        - Phương án có lợi ích ròng cao nhất:
          **{pa_toi_uu}**
        - Lợi ích ròng mô phỏng:
          **{format_vnd(ket_qua_pa[pa_toi_uu])}**
        - Chênh lệch so với tất toán toàn bộ:
          **{format_vnd(chenhlech)}**
        """
    )

    st.caption(
        "Đây là so sánh mô hình, chưa bao gồm phí, "
        "điều kiện cấp tín dụng, hạn mức cho vay, "
        "thuế hoặc các chi phí khác. "
        "Phương án rút một phần giả định ngân hàng cho phép "
        "rút đúng số tiền cần dùng và phần còn lại được "
        "giữ lãi suất kỳ hạn đến ngày đáo hạn ban đầu."
    )

    ai_context_lines.extend([
        f"Số tiền cần dùng: {format_vnd(so_tien_can_dung)}",
        f"Lãi PA1: {format_vnd(lai_pa1)}",
        f"Lãi PA2: {format_vnd(lai_pa2)}",
        f"Lãi PA3: {format_vnd(lai_pa3)}",
        f"Chi phí vay: {format_vnd(lai_vay)}",
        f"Phương án có lợi ích ròng cao nhất: {pa_toi_uu}",
    ])

============================================================
12. CHATBOT GEMINI
============================================================

st.divider()

st.subheader( f"🤖 Trợ lý AI tư vấn tài chính CPA - {GEMINI_MODEL}" )

st.caption( "Hỏi đáp về tiết kiệm, lãi kép, rút trước hạn, " "chia nhỏ sổ và phân tích phương án tài chính." )

if "chat_messages" not in st.session_state:

st.session_state.chat_messages = []

Hiển thị lịch sử

for message in st.session_state.chat_messages:

with st.chat_message(message["role"]):

    st.markdown(message["content"])

Nhập câu hỏi

prompt = st.chat_input( "Nhập câu hỏi của bạn..." )

if prompt:

st.session_state.chat_messages.append({
    "role": "user",
    "content": prompt
})

with st.chat_message("user"):

    st.markdown(prompt)

with st.chat_message("assistant"):

    with st.spinner(
        "Gemini đang phân tích dữ liệu..."
    ):

        try:

            context = "\n".join(
                f"- {line}"
                for line in ai_context_lines
            )

            reply = goi_gemini_chatbot(
                messages=st.session_state.chat_messages,
                context=context
            )

            st.markdown(reply)

            st.session_state.chat_messages.append({
                "role": "assistant",
                "content": reply
            })

        except Exception as error:

            st.error(
                f"Không thể kết nối Gemini API: {error}"
            )

            st.info(
                "Vui lòng kiểm tra API key, "
                "model và kết nối Internet."
            )

============================================================
13. CHÂN TRANG
============================================================

st.divider()

st.caption( f""" CPA Bank Savings Calculator | Version {APP_VERSION}

Cơ sở tính lãi mô phỏng: 365 ngày/năm.

Công cụ hỗ trợ tính toán và tham khảo, không thay thế
xác nhận số liệu hoặc điều khoản chính thức của ngân hàng.

Kết quả cần được kiểm tra theo hợp đồng tiền gửi,
phương thức trả lãi và chính sách tái tục thực tế.
"""


)
