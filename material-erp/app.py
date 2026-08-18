import os
import sqlite3

from flask import Flask, render_template, request, redirect, url_for, flash, g, abort, session

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "erp.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

app = Flask(__name__)
app.config["SECRET_KEY"] = "material-erp-change-me"


# ---------- 数据库 ----------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        schema = f.read()
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(schema)


# ---------- 工具 ----------

@app.template_filter("num")
def num_filter(v):
    """把数字格式化成去掉多余 0 的可读形式。"""
    if v is None:
        return "0"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    if f == int(f):
        return str(int(f))
    return ("%.2f" % f).rstrip("0").rstrip(".")


def stock_of(material_id, db=None):
    """某物料的当前库存 = 入库合计 - 出库合计。"""
    db = db or get_db()
    row = db.execute(
        "SELECT COALESCE(SUM(CASE WHEN type='in' THEN quantity ELSE -quantity END), 0) "
        "FROM transactions WHERE material_id = ?",
        (material_id,),
    ).fetchone()
    return row[0]


# ---------- 首页看板 ----------

@app.route("/")
def index():
    db = get_db()
    material_count = db.execute("SELECT COUNT(*) FROM materials").fetchone()[0]
    supplier_count = db.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
    low_stock = db.execute(
        """
        SELECT m.*,
               COALESCE(SUM(CASE WHEN t.type='in' THEN t.quantity ELSE -t.quantity END), 0) AS stock
        FROM materials m
        LEFT JOIN transactions t ON t.material_id = m.id
        GROUP BY m.id
        HAVING stock <= m.safety_stock
        ORDER BY stock ASC
        """
    ).fetchall()
    in_total = db.execute("SELECT COALESCE(SUM(quantity), 0) FROM transactions WHERE type='in'").fetchone()[0]
    out_total = db.execute("SELECT COALESCE(SUM(quantity), 0) FROM transactions WHERE type='out'").fetchone()[0]
    recent = db.execute("SELECT * FROM transactions ORDER BY id DESC LIMIT 10").fetchall()
    return render_template(
        "index.html",
        material_count=material_count,
        supplier_count=supplier_count,
        low_stock=low_stock,
        low_count=len(low_stock),
        in_total=in_total,
        out_total=out_total,
        recent=recent,
    )


# ---------- 物料档案 ----------

def material_form_data(form):
    try:
        safety = float(form.get("safety_stock", "0") or 0)
    except ValueError:
        safety = 0.0
    return dict(
        code=form.get("code", "").strip(),
        name=form.get("name", "").strip(),
        category=form.get("category", "").strip(),
        spec=form.get("spec", "").strip(),
        unit=form.get("unit", "").strip() or "件",
        safety_stock=safety,
        remark=form.get("remark", "").strip(),
    )


@app.route("/materials")
def materials():
    db = get_db()
    q = request.args.get("q", "").strip()
    sql = """
        SELECT m.*,
               COALESCE(SUM(CASE WHEN t.type='in' THEN t.quantity ELSE -t.quantity END), 0) AS stock
        FROM materials m
        LEFT JOIN transactions t ON t.material_id = m.id
    """
    params = []
    if q:
        sql += " WHERE m.name LIKE ? OR m.code LIKE ? OR m.category LIKE ?"
        like = f"%{q}%"
        params = [like, like, like]
    sql += " GROUP BY m.id ORDER BY m.id DESC"
    rows = db.execute(sql, params).fetchall()
    return render_template("materials.html", rows=rows, q=q)


@app.route("/materials/add", methods=["GET", "POST"])
def material_add():
    db = get_db()
    item = {}
    if request.method == "POST":
        item = material_form_data(request.form)
        if not item["name"]:
            flash("物料名称不能为空", "error")
        else:
            try:
                db.execute(
                    "INSERT INTO materials (code, name, category, spec, unit, safety_stock, remark) "
                    "VALUES (:code, :name, :category, :spec, :unit, :safety_stock, :remark)",
                    item,
                )
                db.commit()
                flash("物料已添加", "success")
                return redirect(url_for("materials"))
            except sqlite3.IntegrityError:
                flash("物料编号已存在，请更换编号", "error")
    return render_template("material_form.html", item=item)


@app.route("/materials/<int:mid>/edit", methods=["GET", "POST"])
def material_edit(mid):
    db = get_db()
    row = db.execute("SELECT * FROM materials WHERE id = ?", (mid,)).fetchone()
    if row is None:
        flash("物料不存在", "error")
        return redirect(url_for("materials"))
    item = dict(row)
    if request.method == "POST":
        item = material_form_data(request.form)
        if not item["name"]:
            flash("物料名称不能为空", "error")
        else:
            try:
                item["id"] = mid
                db.execute(
                    "UPDATE materials SET code=:code, name=:name, category=:category, "
                    "spec=:spec, unit=:unit, safety_stock=:safety_stock, remark=:remark WHERE id=:id",
                    item,
                )
                db.commit()
                flash("物料已更新", "success")
                return redirect(url_for("materials"))
            except sqlite3.IntegrityError:
                flash("物料编号已存在，请更换编号", "error")
    return render_template("material_form.html", item=item)


@app.route("/materials/<int:mid>/delete", methods=["POST"])
def material_delete(mid):
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM transactions WHERE material_id = ?", (mid,)).fetchone()[0]
    if count:
        flash("该物料已有出入库记录，无法删除（请改用编辑修改信息）", "error")
    else:
        db.execute("DELETE FROM materials WHERE id = ?", (mid,))
        db.commit()
        flash("物料已删除", "success")
    return redirect(url_for("materials"))


# ---------- 供应商 ----------

def supplier_form_data(form):
    return dict(
        name=form.get("name", "").strip(),
        contact=form.get("contact", "").strip(),
        phone=form.get("phone", "").strip(),
        address=form.get("address", "").strip(),
        remark=form.get("remark", "").strip(),
    )


@app.route("/suppliers")
def suppliers():
    db = get_db()
    q = request.args.get("q", "").strip()
    if q:
        like = f"%{q}%"
        rows = db.execute(
            "SELECT * FROM suppliers WHERE name LIKE ? OR contact LIKE ? OR phone LIKE ? ORDER BY id DESC",
            (like, like, like),
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM suppliers ORDER BY id DESC").fetchall()
    return render_template("suppliers.html", rows=rows, q=q)


@app.route("/suppliers/add", methods=["GET", "POST"])
def supplier_add():
    db = get_db()
    item = {}
    if request.method == "POST":
        item = supplier_form_data(request.form)
        if not item["name"]:
            flash("供应商名称不能为空", "error")
        else:
            try:
                db.execute(
                    "INSERT INTO suppliers (name, contact, phone, address, remark) "
                    "VALUES (:name, :contact, :phone, :address, :remark)",
                    item,
                )
                db.commit()
                flash("供应商已添加", "success")
                return redirect(url_for("suppliers"))
            except sqlite3.IntegrityError:
                flash("供应商名称已存在", "error")
    return render_template("supplier_form.html", item=item)


@app.route("/suppliers/<int:sid>/edit", methods=["GET", "POST"])
def supplier_edit(sid):
    db = get_db()
    row = db.execute("SELECT * FROM suppliers WHERE id = ?", (sid,)).fetchone()
    if row is None:
        flash("供应商不存在", "error")
        return redirect(url_for("suppliers"))
    item = dict(row)
    if request.method == "POST":
        item = supplier_form_data(request.form)
        if not item["name"]:
            flash("供应商名称不能为空", "error")
        else:
            try:
                item["id"] = sid
                db.execute(
                    "UPDATE suppliers SET name=:name, contact=:contact, phone=:phone, "
                    "address=:address, remark=:remark WHERE id=:id",
                    item,
                )
                db.commit()
                flash("供应商已更新", "success")
                return redirect(url_for("suppliers"))
            except sqlite3.IntegrityError:
                flash("供应商名称已存在", "error")
    return render_template("supplier_form.html", item=item)


@app.route("/suppliers/<int:sid>/delete", methods=["POST"])
def supplier_delete(sid):
    db = get_db()
    db.execute("DELETE FROM suppliers WHERE id = ?", (sid,))
    db.commit()
    flash("供应商已删除", "success")
    return redirect(url_for("suppliers"))


# ---------- 入库 / 出库 ----------

@app.route("/stock-in", methods=["GET", "POST"])
def stock_in():
    db = get_db()
    materials_rows = db.execute("SELECT * FROM materials ORDER BY name").fetchall()
    supplier_rows = db.execute("SELECT * FROM suppliers ORDER BY name").fetchall()
    if request.method == "POST":
        material_id = request.form.get("material_id", type=int)
        qty_str = request.form.get("quantity", "")
        price_str = request.form.get("unit_price", "0")
        supplier_id = request.form.get("supplier_id", type=int) or None
        handler = request.form.get("handler", "").strip()
        remark = request.form.get("remark", "").strip()

        m = db.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone() if material_id else None
        error = None
        quantity = 0.0
        if m is None:
            error = "请选择物料"
        else:
            try:
                quantity = float(qty_str)
                if quantity <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                error = "数量必须为正数"

        if error is None:
            try:
                unit_price = float(price_str or 0)
            except ValueError:
                unit_price = 0.0
            sup_name = None
            if supplier_id:
                s = db.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
                sup_name = s["name"] if s else None
            db.execute(
                "INSERT INTO transactions (material_id, type, quantity, unit_price, supplier_id, supplier_name, "
                "material_code, material_name, unit, handler, remark) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (m["id"], "in", quantity, unit_price, supplier_id, sup_name,
                 m["code"], m["name"], m["unit"], handler, remark),
            )
            db.commit()
            flash(f"入库成功：{m['name']} × {quantity} {m['unit']}", "success")
            return redirect(url_for("transactions"))
        else:
            flash(error, "error")
    return render_template("stock_in.html", materials=materials_rows, suppliers=supplier_rows)


@app.route("/stock-out", methods=["GET", "POST"])
def stock_out():
    db = get_db()
    materials_rows = db.execute("SELECT * FROM materials ORDER BY name").fetchall()
    if request.method == "POST":
        material_id = request.form.get("material_id", type=int)
        qty_str = request.form.get("quantity", "")
        handler = request.form.get("handler", "").strip()
        remark = request.form.get("remark", "").strip()

        m = db.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone() if material_id else None
        error = None
        quantity = 0.0
        if m is None:
            error = "请选择物料"
        else:
            try:
                quantity = float(qty_str)
                if quantity <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                error = "数量必须为正数"

        if error is None:
            current = stock_of(m["id"])
            if quantity > current:
                flash(f"库存不足：当前库存 {num_filter(current)} {m['unit']}，无法出库 {quantity} {m['unit']}", "error")
            else:
                db.execute(
                    "INSERT INTO transactions (material_id, type, quantity, unit_price, supplier_id, supplier_name, "
                    "material_code, material_name, unit, handler, remark) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (m["id"], "out", quantity, 0, None, None,
                     m["code"], m["name"], m["unit"], handler, remark),
                )
                db.commit()
                flash(f"出库成功：{m['name']} × {quantity} {m['unit']}", "success")
                return redirect(url_for("transactions"))
        else:
            flash(error, "error")
    return render_template("stock_out.html", materials=materials_rows)


# ---------- 出入库流水 ----------

@app.route("/transactions")
def transactions():
    db = get_db()
    ttype = request.args.get("type", "").strip()
    material_id = request.args.get("material_id", type=int)
    q = request.args.get("q", "").strip()
    sql = "SELECT * FROM transactions WHERE 1=1"
    params = []
    if ttype in ("in", "out"):
        sql += " AND type = ?"
        params.append(ttype)
    if material_id:
        sql += " AND material_id = ?"
        params.append(material_id)
    if q:
        sql += " AND (material_name LIKE ? OR material_code LIKE ? OR handler LIKE ? OR remark LIKE ?)"
        like = f"%{q}%"
        params += [like, like, like, like]
    sql += " ORDER BY id DESC LIMIT 500"
    rows = db.execute(sql, params).fetchall()
    materials_rows = db.execute("SELECT id, code, name FROM materials ORDER BY name").fetchall()
    return render_template(
        "transactions.html",
        rows=rows,
        materials=materials_rows,
        ttype=ttype,
        material_id=material_id,
        q=q,
    )


# ---------- 管理员：数据库浏览 ----------

@app.template_filter("cell")
def cell_filter(v):
    if v is None:
        return "NULL"
    if isinstance(v, bytes):
        return f"<blob {len(v)} bytes>"
    return str(v)


def get_table_names(db):
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def admin_tables():
    db = get_db()
    tables = []
    for name in get_table_names(db):
        count = db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        tables.append({"name": name, "count": count})
    return tables


@app.route("/admin")
def admin():
    return render_template("admin.html", tables=admin_tables(), query_result=None)


@app.route("/admin/table/<table_name>")
def admin_table(table_name):
    db = get_db()
    if table_name not in get_table_names(db):
        abort(404)
    columns = [r["name"] for r in db.execute(f'PRAGMA table_info("{table_name}")').fetchall()]
    total = db.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
    per_page = 50
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = request.args.get("page", 1, type=int) or 1
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages
    offset = (page - 1) * per_page
    rows = db.execute(
        f'SELECT rowid AS _rowid, * FROM "{table_name}" ORDER BY rowid DESC LIMIT ? OFFSET ?', (per_page, offset)
    ).fetchall()
    return render_template(
        "admin_table.html",
        table_name=table_name, columns=columns, rows=rows,
        total=total, page=page, per_page=per_page, total_pages=total_pages,
    )


ADMIN_READONLY_KEYWORDS = ("SELECT", "PRAGMA", "WITH", "EXPLAIN")


@app.route("/admin/query", methods=["POST"])
def admin_query():
    db = get_db()
    sql = request.form.get("sql", "").strip()
    if not sql:
        flash("请输入 SQL 语句", "error")
        return redirect(url_for("admin"))
    keyword = sql.lstrip().split(None, 1)[0].upper()
    if keyword not in ADMIN_READONLY_KEYWORDS:
        flash("仅允许只读查询（SELECT / PRAGMA / WITH / EXPLAIN）", "error")
        return redirect(url_for("admin"))
    try:
        cur = db.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(200)
    except Exception as e:
        flash(f"SQL 执行出错：{e}", "error")
        return redirect(url_for("admin"))
    query_result = {"sql": sql, "columns": columns, "rows": rows, "truncated": len(rows) == 200}
    return render_template("admin.html", tables=admin_tables(), query_result=query_result)


# ---------- 管理员：登录 ----------

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "123456"

ADMIN_ROUTES = {"admin", "admin_table", "admin_query", "admin_add", "admin_edit", "admin_delete"}


@app.before_request
def require_admin_login():
    if request.endpoint in ADMIN_ROUTES and not session.get("logged_in"):
        return redirect(url_for("admin_login"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session["logged_in"] = True
            flash("登录成功", "success")
            return redirect(url_for("admin"))
        flash("用户名或密码错误", "error")
    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("已退出登录", "success")
    return redirect(url_for("admin_login"))


# ---------- 管理员：直接增删改 ----------

def table_info(db, table_name):
    """返回 (所有列信息列表, 主键列名列表)。"""
    cols = []
    pk_cols = []
    for r in db.execute(f'PRAGMA table_info("{table_name}")').fetchall():
        cols.append({
            "name": r["name"], "type": r["type"], "pk": r["pk"],
            "notnull": r["notnull"], "dflt": r["dflt_value"],
        })
        if r["pk"]:
            pk_cols.append(r["name"])
    return cols, pk_cols


@app.route("/admin/table/<table_name>/add", methods=["GET", "POST"])
def admin_add(table_name):
    db = get_db()
    if table_name not in get_table_names(db):
        abort(404)
    cols, pk_cols = table_info(db, table_name)
    editable = [c for c in cols if c["name"] not in pk_cols]
    if request.method == "POST":
        names, values = [], []
        for c in editable:
            val = request.form.get(c["name"], "")
            if val == "" and c["dflt"] is not None:
                continue  # 留空且有默认值，交给数据库默认值
            names.append(c["name"])
            values.append(val)
        if names:
            placeholders = ", ".join("?" for _ in names)
            cols_sql = ", ".join(f'"{n}"' for n in names)
            db.execute(f'INSERT INTO "{table_name}" ({cols_sql}) VALUES ({placeholders})', values)
        else:
            db.execute(f'INSERT INTO "{table_name}" DEFAULT VALUES')
        db.commit()
        flash(f"已在 {table_name} 中新增一条记录", "success")
        return redirect(url_for("admin_table", table_name=table_name))
    return render_template("admin_edit.html", table_name=table_name, columns=editable, row={}, adding=True)


@app.route("/admin/table/<table_name>/edit/<int:rowid>", methods=["GET", "POST"])
def admin_edit(table_name, rowid):
    db = get_db()
    if table_name not in get_table_names(db):
        abort(404)
    cols, pk_cols = table_info(db, table_name)
    editable = [c for c in cols if c["name"] not in pk_cols]
    if request.method == "POST":
        values = [request.form.get(c["name"], "") for c in editable]
        set_clause = ", ".join(f'"{c["name"]}" = ?' for c in editable)
        db.execute(f'UPDATE "{table_name}" SET {set_clause} WHERE rowid = ?', values + [rowid])
        db.commit()
        flash(f"已更新 {table_name} 中 rowid={rowid} 的记录", "success")
        return redirect(url_for("admin_table", table_name=table_name))
    raw = db.execute(f'SELECT * FROM "{table_name}" WHERE rowid = ?', (rowid,)).fetchone()
    if raw is None:
        flash("记录不存在", "error")
        return redirect(url_for("admin_table", table_name=table_name))
    row = dict(raw)
    for c in cols:
        if row.get(c["name"]) is None:
            row[c["name"]] = ""
    return render_template("admin_edit.html", table_name=table_name, columns=editable, row=row, adding=False)


@app.route("/admin/table/<table_name>/delete/<int:rowid>", methods=["POST"])
def admin_delete(table_name, rowid):
    db = get_db()
    if table_name not in get_table_names(db):
        abort(404)
    db.execute(f'DELETE FROM "{table_name}" WHERE rowid = ?', (rowid,))
    db.commit()
    flash(f"已删除 {table_name} 中 rowid={rowid} 的记录", "success")
    return redirect(url_for("admin_table", table_name=table_name))


# ---------- 启动 ----------

init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
