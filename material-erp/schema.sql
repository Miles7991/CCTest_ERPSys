-- 物料档案
CREATE TABLE IF NOT EXISTS materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE,
    name TEXT NOT NULL,
    category TEXT DEFAULT '',
    spec TEXT DEFAULT '',
    unit TEXT DEFAULT '件',
    safety_stock REAL DEFAULT 0,
    remark TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- 供应商
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    contact TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    address TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- 出入库流水（物料/供应商名称做快照，保证历史可追溯）
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    material_id INTEGER,
    type TEXT NOT NULL CHECK (type IN ('in', 'out')),
    quantity REAL NOT NULL,
    unit_price REAL DEFAULT 0,
    material_code TEXT,
    material_name TEXT,
    unit TEXT,
    supplier_id INTEGER,
    supplier_name TEXT,
    handler TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_tx_material ON transactions(material_id);
CREATE INDEX IF NOT EXISTS idx_tx_created ON transactions(created_at);
