# คู่มือเริ่มต้น AIGIS (v1.5.1)

AIGIS คือปลั๊กอินผู้ช่วย AI โอเพนซอร์สจาก **APT.Spaces** สำหรับ **QGIS 3.40–3.44+** (รองรับ Qt5 และ Qt6) ใช้ตรวจสอบชั้นข้อมูลด้วยระบบเติมคำอัตโนมัติ `@mention` รันเครื่องมือ Processing โหลดแผนที่ฐาน ดาวน์โหลดข้อมูล OpenStreetMap คิวรี GeoPackage หรือ PostGIS ด้วย SQL ทำงานใน Print Layout Designer และบันทึกค่าที่ชอบลงในโปรไฟล์ผู้ใช้หลายบัญชี `memory.md`

## การติดตั้ง
ดาวน์โหลดหรือสร้างไฟล์ `dist/aigis-1.5.1.zip` เปิด QGIS → *Plugins → Manage and Install Plugins → Install from ZIP* แล้วเปิดใช้งาน **AIGIS**

## การใช้งาน
- คลิกไอคอน **AIGIS** บนแถบเครื่องมือของ QGIS หรือในหน้าต่าง **Print Layout Designer** (ใช้แบ็กเอนด์และประวัติแชทร่วมกัน พร้อมบริบทของเลย์เอาต์และ Atlas ที่เปิดอยู่)
- พิมพ์ `@` ในช่องแชทเพื่อเลือกชั้นข้อมูลที่โหลดไว้ วางภาพหน้าจอด้วย `Ctrl+V` (คลิกที่รูปหรือไฟล์แนบเพื่อดูภาพขนาดเต็ม) และดูแถบแสดงขนาด Context Window แบบไดนามิกด้านล่างพร้อมปุ่ม **Compact** สำหรับย่อแชทยาวๆ
- สลับบริการ AI ได้ตลอดเวลา (**Local Agent CLI**, API key ส่วนตัว หรือ **Ollama** แบบออฟไลน์ที่ `http://localhost:11434/v1`) พร้อม **Context Handoff** อัตโนมัติจากประวัติแชทปัจจุบัน และใช้เมนู **Report a Bug** ด้านบนเพื่อเปิด GitHub Issue หรือ **Copy Debug Info**
- เปิด **Settings** เพื่อจัดการโปรไฟล์ **Users** (`memory.md`) ธีม **Light/Dark** อินเทอร์เฟซ **13 ภาษา** และหน้า **Help แบบพับเปิด-ปิดได้ 8 หัวข้อ**

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
