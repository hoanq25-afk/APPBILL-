"""
ỨNG DỤNG QUẢN LÝ QUÁN F&B
Chạy: streamlit run app.py

Cài đặt:
    pip install -r requirements.txt

Tài khoản Admin mặc định:
    Username: admin
    Password: admin123

Nên đổi thông tin đăng nhập bằng biến môi trường:
    FNB_ADMIN_USERNAME
    FNB_ADMIN_PASSWORD

Cấu hình QR VietQR (không bắt buộc):
    FNB_BANK_ID       Ví dụ: MB, VCB, BIDV, ACB
    FNB_ACCOUNT_NO    Số tài khoản nhận tiền
    FNB_ACCOUNT_NAME  Tên chủ tài khoản

Chatbot AI (không bắt buộc):
    OPENAI_API_KEY
    OPENAI_MODEL      Mặc định: gpt-4o-mini
"""

import os
import hashlib
import hmac
import sqlite3
from datetime import datetime
from urllib.parse import quote

import streamlit as st

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None
