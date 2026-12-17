import os
import sqlite3
import secrets
import html
import smtplib
import ssl
from email.message import EmailMessage
from functools import wraps
from datetime import datetime, timezone
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, abort

APP_NAME = "محمد لشحن البطاقات والألعاب"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "almrausiabdulla@gmail.com")
BENEFIT_NUMBER = os.environ.get("BENEFIT_NUMBER", "33792428")
DATABASE = os.environ.get("DATABASE_PATH", "store.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "CHANGE-ME-before-deployment-" + secrets.token_hex(16))

PRODUCTS = {
    "psn-10": ("بطاقة PlayStation 10 د.ب", 10.0, "بطاقات شحن"),
    "psn-20": ("بطاقة PlayStation 20 د.ب", 20.0, "بطاقات شحن"),
    "psn-50": ("بطاقة PlayStation 50 د.ب", 50.0, "بطاقات شحن"),
    "ps-plus": ("اشتراك PlayStation Plus", 12.0, "اشتراكات"),
    "game-15": ("لعبة رقمية (قيمة 15 د.ب)", 15.0, "ألعاب رقمية"),
}

PAGE = r"""
<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | {{ app_name }}</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#10101b;color:#f7f5ff;font-family:Arial,sans-serif}
header{background:linear-gradient(120deg,#21183b,#17172a);padding:28px 16px;text-align:center;border-bottom:2px solid #8055df}
h1{margin:0;color:#c5a8ff;font-size:26px}header p{color:#ddd;margin-bottom:0}
main{max-width:760px;margin:24px auto;padding:0 14px}.panel,.product{background:#1d1d32;border:1px solid #34314d;border-radius:15px;padding:18px;margin:14px 0}
.products{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.product h3{margin:5px 0 10px}.price{color:#c5a8ff;font-weight:bold;font-size:19px}
label{display:block;margin:12px 0 6px}input,select,textarea{width:100%;padding:12px;border-radius:8px;border:1px solid #55506e;background:#111120;color:white}
button,.btn{display:inline-block;background:#7650d8;color:white;border:0;padding:12px 18px;border-radius:9px;text-decoration:none;cursor:pointer;font-weight:bold}
button.full{width:100%;margin-top:14px}.muted{color:#b9b5c9;font-size:13px}.notice{background:#17392e;padding:13px;border-radius:10px;margin:12px 0}
.error{background:#49252b;padding:12px;border-radius:10px}.flash{background:#30304c;padding:10px;border-radius:8px;margin:10px 0}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:9px;border-bottom:1px solid #444;text-align:right;vertical-align:top}
a{color:#cbb6ff}.inline{display:inline}.small{font-size:12px}
</style></head>
<body>
<header><h1>🎮 {{ app_name }}</h1><p>بطاقات شحن • ألعاب رقمية • اشتراكات PlayStation</p></header>
<main>
{% with messages=get_flashed_messages() %}{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{% endwith %}
{{ body|safe }}
</main></body></html>
"""

def db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL,
            product_id TEXT NOT NULL, product_name TEXT NOT NULL,
            price REAL NOT NULL, payment_ref TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'بانتظار التحقق من الدفع',
            delivery_code TEXT, created_at TEXT NOT NULL
        )""")

def send_email(to_email, subject, body):
    host = os.environ.get("SMTP_HOST")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    if not all([host, user, password, to_email]):
        app.logger.warning("Email not sent: SMTP settings are incomplete.")
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("MAIL_FROM", user)
    msg["To"] = to_email
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(user, password)
            server.send_message(msg)
        return True
    except Exception:
        app.logger.exception("Email sending failed")
        return False

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]

@app.context_processor
def inject_csrf():
    return {"csrf": csrf_token}

@app.before_request
def protect_posts():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        expected = session.get("csrf", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "طلب غير صالح. أعد تحميل الصفحة وحاول مرة أخرى.")

@app.route("/")
def home():
    cards = ""
    for pid, (name, price, category) in PRODUCTS.items():
        cards += f"""<div class="product"><div class="muted">{category}</div><h3>{name}</h3>
        <div class="price">{price:.2f} د.ب</div>
        <p><a class="btn" href="{url_for('checkout', product_id=pid)}">اطلب الآن</a></p></div>"""
    body = f"""
    <section class="panel"><h2>أهلاً بك في متجر محمد</h2>
    <p>اختر البطاقة أو الاشتراك أو اللعبة التي تريدها.</p>
    <div class="notice"><b>الدفع عبر BenefitPay</b><br>حوّل قيمة الطلب إلى الرقم:
    <h2 style="margin:8px 0">{BENEFIT_NUMBER}</h2>
    <span class="muted">أرسل الطلب ورقم مرجع التحويل. سيتم التحقق من الدفع يدوياً قبل تسليم المنتج.</span></div></section>
    <h2>المنتجات</h2><div class="products">{cards}</div>
    <p class="muted">تنبيه: المنتجات والأسعار المعروضة تجريبية وقابلة للتعديل قبل إطلاق المتجر. تأكد من مطابقة منطقة حساب PlayStation للبطاقة أو اللعبة.</p>
    <p><a href="{url_for('login')}">دخول الإدارة</a></p>"""
    return render_template_string(PAGE, title="الرئيسية", app_name=APP_NAME, body=body)

@app.route("/checkout/<product_id>")
def checkout(product_id):
    if product_id not in PRODUCTS:
        abort(404)
    name, price, category = PRODUCTS[product_id]
    body = f"""
    <div class="panel"><h2>إتمام الطلب</h2><p>{name} — <b>{price:.2f} د.ب</b></p>
    <div class="notice">حوّل المبلغ إلى BenefitPay: <b>{BENEFIT_NUMBER}</b></div>
    <form method="post" action="{url_for('create_order')}">
    <input type="hidden" name="_csrf" value="{csrf_token()}">
    <input type="hidden" name="product_id" value="{product_id}">
    <label>الاسم</label><input name="customer" maxlength="80" required>
    <label>البريد الإلكتروني لاستلام تأكيد الطلب والتسليم</label><input type="email" name="email" maxlength="150" required>
    <label>رقم الهاتف</label><input name="phone" maxlength="30" required>
    <label>رقم مرجع تحويل BenefitPay</label><input name="payment_ref" maxlength="100" required>
    <button class="full" type="submit">إرسال الطلب</button></form>
    <p class="muted">إرسال الطلب لا يعني تأكيد الدفع. لا ترسل كلمة مرور أو بيانات بطاقة بنكية.</p></div>"""
    return render_template_string(PAGE, title="إتمام الطلب", app_name=APP_NAME, body=body)

@app.route("/order", methods=["POST"])
def create_order():
    pid = request.form.get("product_id", "")
    if pid not in PRODUCTS:
        abort(400)
    customer = request.form.get("customer", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    payment_ref = request.form.get("payment_ref", "").strip()
    if not all([customer, email, phone, payment_ref]) or len(customer) > 80 or len(email) > 150:
        abort(400, "يرجى إدخال جميع البيانات بشكل صحيح.")
    name, price, category = PRODUCTS[pid]
    with db() as c:
        cur = c.execute("""INSERT INTO orders(customer,email,phone,product_id,product_name,price,payment_ref,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (customer, email, phone, pid, name, price, payment_ref, datetime.now(timezone.utc).isoformat()))
        order_id = cur.lastrowid
    customer_body = f"""مرحباً {customer}،
تم استلام طلبك رقم #{order_id} في {APP_NAME}.
المنتج: {name}
القيمة: {price:.2f} دينار بحريني
حالة الطلب: بانتظار التحقق من الدفع.
سنرسل كود المنتج إلى هذا البريد بعد تأكيد وصول المبلغ."""
    admin_body = f"""طلب جديد #{order_id}
العميل: {customer}
البريد: {email}
الهاتف: {phone}
المنتج: {name}
القيمة: {price:.2f} د.ب
مرجع التحويل: {payment_ref}
الحالة: بانتظار التحقق من الدفع."""
    send_email(email, f"استلام طلبك #{order_id} - {APP_NAME}", customer_body)
    send_email(ADMIN_EMAIL, f"طلب جديد #{order_id} - {APP_NAME}", admin_body)
    body = f"""<div class="panel"><h2>تم استلام طلبك بنجاح</h2>
    <p>رقم الطلب: <b>#{order_id}</b></p><p>سيتم التحقق من التحويل ثم إرسال المنتج إلى بريدك الإلكتروني.</p>
    <p class="muted">إذا لم تصلك رسالة، تحقق من مجلد الرسائل غير المرغوب فيها.</p>
    <a class="btn" href="{url_for('home')}">العودة للمتجر</a></div>"""
    return render_template_string(PAGE, title="تم استلام الطلب", app_name=APP_NAME, body=body)

@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not password:
            flash("يجب ضبط ADMIN_PASSWORD في إعدادات الاستضافة أولاً.")
        elif secrets.compare_digest(request.form.get("password", ""), password):
            session["admin"] = True
            session.pop("csrf", None)
            return redirect(url_for("dashboard"))
        else:
            flash("كلمة المرور غير صحيحة.")
    body = f"""<div class="panel"><h2>دخول الإدارة</h2><form method="post">
    <input type="hidden" name="_csrf" value="{csrf_token()}">
    <label>كلمة مرور الإدارة</label><input type="password" name="password" required>
    <button class="full">دخول</button></form></div>"""
    return render_template_string(PAGE, title="دخول الإدارة", app_name=APP_NAME, body=body)

@app.route("/admin")
@admin_required
def dashboard():
    with db() as c:
        orders = c.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    rows = ""
    for o in orders:
        rows += f"""<tr><td>#{o['id']}<br>{o['created_at'][:10]}</td>
        <td>{o['customer']}<br>{o['email']}<br>{o['phone']}</td>
        <td>{o['product_name']}<br>{o['price']:.2f} د.ب</td>
        <td>{o['payment_ref']}</td><td>{o['status']}</td>
        <td><a href="{url_for('manage_order', order_id=o['id'])}">فتح الطلب</a></td></tr>"""
    body = f"""<div class="panel"><h2>لوحة إدارة الطلبات</h2>
    <p><a href="{url_for('logout')}">تسجيل الخروج</a></p>
    <div style="overflow-x:auto"><table><tr><th>الطلب</th><th>العميل</th><th>المنتج</th><th>مرجع الدفع</th><th>الحالة</th><th>إجراء</th></tr>
    {rows or '<tr><td colspan="6">لا توجد طلبات حتى الآن.</td></tr>'}</table></div></div>"""
    return render_template_string(PAGE, title="الإدارة", app_name=APP_NAME, body=body)

@app.route("/admin/order/<int:order_id>", methods=["GET", "POST"])
@admin_required
def manage_order(order_id):
    with db() as c:
        o = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not o:
        abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("delivery_code", "").strip()
        if action == "paid":
            with db() as c:
                c.execute("UPDATE orders SET status=? WHERE id=?", ("تم تأكيد الدفع", order_id))
            flash("تم تحديث الحالة. يمكنك الآن إدخال كود المنتج وتسليمه.")
        elif action == "deliver":
            if not code:
                flash("أدخل كود المنتج أولاً.")
            else:
                with db() as c:
                    c.execute("UPDATE orders SET status=?, delivery_code=? WHERE id=?",
                              ("تم التسليم", code, order_id))
                body_text = f"""مرحباً {o['customer']}،
تم تأكيد الدفع وتسليم طلبك #{order_id}.
المنتج: {o['product_name']}
كود المنتج: {code}
شكراً لشرائك من {APP_NAME}."""
                ok = send_email(o["email"], f"كود طلبك #{order_id} - {APP_NAME}", body_text)
                if ok:
                    flash("تم حفظ الطلب وإرسال الكود إلى بريد العميل.")
                else:
                    flash("تم حفظ الكود، لكن فشل إرسال البريد. تحقق من إعدادات SMTP ثم أعد الإرسال يدوياً.")
        return redirect(url_for("manage_order", order_id=order_id))
    body = f"""<div class="panel"><h2>الطلب #{o['id']}</h2>
    <p>العميل: {o['customer']} — {o['email']} — {o['phone']}</p>
    <p>المنتج: {o['product_name']} — {o['price']:.2f} د.ب</p>
    <p>مرجع BenefitPay: {o['payment_ref']}</p><p>الحالة الحالية: <b>{o['status']}</b></p>
    <form method="post"><input type="hidden" name="_csrf" value="{csrf_token()}">
    <button name="action" value="paid">تأكيد وصول الدفع</button></form>
    <hr><form method="post"><input type="hidden" name="_csrf" value="{csrf_token()}">
    <label>كود البطاقة أو اللعبة (بعد تأكيد الدفع فقط)</label>
    <textarea name="delivery_code" rows="3" required></textarea>
    <button class="full" name="action" value="deliver">إرسال الكود إلى العميل</button></form>
    <p><a href="{url_for('dashboard')}">العودة للطلبات</a></p></div>"""
    return render_template_string(PAGE, title=f"الطلب {order_id}", app_name=APP_NAME, body=body)

@app.route("/admin/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.errorhandler(400)
def bad_request(e):
    return render_template_string(PAGE, title="خطأ", app_name=APP_NAME,
        body=f'<div class="panel error">{getattr(e, "description", "طلب غير صالح")}</div>'), 400

@app.errorhandler(404)
def not_found(e):
    return render_template_string(PAGE, title="غير موجود", app_name=APP_NAME,
        body='<div class="panel">الصفحة غير موجودة.</div>'), 404

init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
