"""可选：写入一批演示数据，方便快速体验。用法：python seed.py"""
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "erp.db")


def seed():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        conn.executescript(f.read())

    suppliers = [
        ("华东五金有限公司", "张伟", "13800000001", "上海市嘉定区"),
        ("南方塑胶制品厂", "李娜", "13800000002", "广东东莞"),
    ]
    for s in suppliers:
        conn.execute(
            "INSERT OR IGNORE INTO suppliers (name, contact, phone, address) VALUES (?, ?, ?, ?)", s
        )

    materials = [
        ("M-001", "不锈钢螺丝", "五金", "M6×20", "个", 500),
        ("M-002", "ABS 塑料颗粒", "原料", "通用级", "kg", 200),
        ("M-003", "瓦楞纸箱", "包装", "40×30×30", "个", 100),
    ]
    for m in materials:
        conn.execute(
            "INSERT OR IGNORE INTO materials (code, name, category, spec, unit, safety_stock) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            m,
        )

    conn.commit()
    conn.close()
    print("演示数据已写入（已存在则跳过）。")


if __name__ == "__main__":
    seed()
