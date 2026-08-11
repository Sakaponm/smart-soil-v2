import streamlit as st
import folium
from streamlit_folium import st_folium
import psycopg2
from fpdf import FPDF
import re
from datetime import datetime

st.set_page_config(page_title="หมอดินอัจฉริยะ v2", layout="wide")

st.title("🌱 แอปหมอดินอัจฉริยะ (Smart Soil Doctor v2)")
st.write("ระบบวิเคราะห์ดิน แนะนำการใส่ปุ๋ยเฉพาะแปลง บันทึกประวัติ และ Export PDF")

# --- FUNCTION กรองข้อความให้ปลอดภัยสำหรับ FPDF ---
def safe_ascii(text):
    if not isinstance(text, str):
        text = str(text)
    cleaned = re.sub(r'[^\x20-\x7E]', '', text).strip()
    return cleaned if cleaned else "N/A"

# --- 1. FUNCTION เชื่อมต่อ PostGIS & บันทึกประวัติ ---
def get_db_connection():
    return psycopg2.connect(
        host="localhost", port=5432, database="smart_soil_db",
        user="postgres", password="mysecretpassword", connect_timeout=2
    )

def get_soil_series_from_postgis(lat, lon):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        query = """
            SELECT series_name, soil_texture 
            FROM soil_series_map 
            WHERE ST_Contains(geom, ST_SetSRID(ST_Point(%s, %s), 4326)) 
            LIMIT 1;
        """
        cursor.execute(query, (lon, lat))
        result = cursor.fetchone()
        cursor.close()
        conn.close()
        if result:
            return {"name": result[0], "texture": result[1], "source": "PostGIS GIS Database"}
    except Exception:
        pass
    return {"name": "Korat Series", "texture": "Sandy Loam", "source": "Backup Coordinate System"}

def save_analysis_history(crop_type, area_rai, lat, lon, ph, ec, n, p, k):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        create_table_query = """
            CREATE TABLE IF NOT EXISTS soil_analysis_history (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                crop_type VARCHAR(100),
                area_rai FLOAT,
                latitude FLOAT,
                longitude FLOAT,
                ph_value FLOAT,
                ec_value FLOAT,
                n_val INT,
                p_val INT,
                k_val INT
            );
        """
        cursor.execute(create_table_query)
        insert_query = """
            INSERT INTO soil_analysis_history 
            (crop_type, area_rai, latitude, longitude, ph_value, ec_value, n_val, p_val, k_val)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
        """
        cursor.execute(insert_query, (crop_type, area_rai, lat, lon, ph, ec, n, p, k))
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Exception:
        return False

def load_analysis_history():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        query = """
            SELECT created_at, crop_type, area_rai, latitude, longitude, ph_value, ec_value, n_val, p_val, k_val 
            FROM soil_analysis_history 
            ORDER BY created_at DESC LIMIT 10;
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        return rows
    except Exception:
        return []

# --- 2. FUNCTION สร้างไฟล์ PDF ---
def generate_pdf_report(crop_type, area_rai, lat, lon, soil_info, ph, ec, n, p, k):
    crop_map = {
        "ทุเรียน (v1)": "Durian (v1)", "ข้าว (นาปี)": "In-season Rice",
        "ข้าว (นาปรัง)": "Off-season Rice", "มันสำปะหลัง": "Cassava",
        "อ้อย": "Sugarcane", "ข้าวโพดเลี้ยงสัตว์": "Maize / Corn"
    }
    crop_en = crop_map.get(crop_type, "Crop")
    soil_name = safe_ascii(soil_info.get("name", "Korat Series"))
    soil_texture = safe_ascii(soil_info.get("texture", "Sandy Loam"))
    soil_source = safe_ascii(soil_info.get("source", "Backup System"))

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", style="B", size=14)
    pdf.cell(190, 8, txt="Smart Soil Doctor v2 - Comprehensive Report", ln=True, align="C")
    pdf.set_font("Helvetica", size=10)
    pdf.cell(190, 6, txt=f"Selected Crop: {crop_en} | Target Area: {area_rai} Rai", ln=True, align="C")
    pdf.ln(3)
    
    pdf.set_font("Helvetica", style="B", size=11)
    pdf.cell(190, 6, txt="1. Raw Input & Location Information", ln=True)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(190, 5, txt=f"- GPS Coordinates: Latitude {lat:.4f}, Longitude {lon:.4f}", ln=True)
    pdf.cell(190, 5, txt=f"- Soil Series (PostGIS): {soil_name} ({soil_texture})", ln=True)
    pdf.cell(190, 5, txt=f"- Data Source: {soil_source}", ln=True)
    pdf.ln(2)

    pdf.set_font("Helvetica", style="B", size=11)
    pdf.cell(190, 6, txt="2. Raw Soil Sensor Readings", ln=True)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(190, 5, txt=f"- Soil pH: {ph} | Electrical Conductivity (EC): {ec} mS/cm", ln=True)
    pdf.cell(190, 5, txt=f"- Nitrogen (N): {n} mg/kg | Phosphorus (P): {p} mg/kg | Potassium (K): {k} mg/kg", ln=True)
    pdf.ln(2)

    pdf.set_font("Helvetica", style="B", size=11)
    pdf.cell(190, 6, txt="3. Management Notices", ln=True)
    pdf.set_font("Helvetica", size=9)
    if ph < 5.5:
        pdf.cell(190, 5, txt="- Warning: Low pH (<5.5). Apply Dolomite 100 kg/rai before land preparation.", ln=True)
    else:
        pdf.cell(190, 5, txt="- Soil pH is within optimal range.", ln=True)
        
    if ec > 2.0:
        pdf.cell(190, 5, txt="- Warning: High EC (>2.0 mS/cm). Reduce chemical fertilizers by 20%.", ln=True)

    return bytes(pdf.output())

# --- ฐานข้อมูลจังหวัด/อำเภอ ---
PROVINCE_COORDS = {
    "นครราชสีมา": {"lat": 14.9799, "lon": 102.0978, "districts": {"เมืองนครราชสีมา": (14.9799, 102.0978), "ด่านขุนทด": (15.2138, 101.7701), "ครบุรี": (14.5255, 102.1818)}},
    "ขอนแก่น": {"lat": 16.4322, "lon": 102.8236, "districts": {"เมืองขอนแก่น": (16.4322, 102.8236), "ชุมแพ": (16.5447, 102.0988)}},
    "สุพรรณบุรี": {"lat": 14.4745, "lon": 100.1176, "districts": {"เมืองสุพรรณบุรี": (14.4745, 100.1176), "เดิมบางนางบวช": (14.8322, 100.0888)}}
}

# --- SIDEBAR UI ---
st.sidebar.header("1. ข้อมูลการเพาะปลูก")
crop_type = st.sidebar.selectbox("เลือกชนิดพืช", ["ทุเรียน (v1)", "ข้าว (นาปี)", "ข้าว (นาปรัง)", "มันสำปะหลัง", "อ้อย", "ข้าวโพดเลี้ยงสัตว์"])
area_rai = st.sidebar.number_input("ขนาดพื้นที่ปลูก (ไร่)", min_value=0.5, value=5.0, step=0.5)

st.sidebar.header("2. ระบุตำแหน่งแปลงปลูก")
loc_method = st.sidebar.radio("รูปแบบการระบุตำแหน่ง", ["ปักหมุดบนแผนที่", "เลือก จังหวัด / อำเภอ", "กรอกพิกัด Lat/Long"])

selected_lat, selected_lon = 15.1234, 102.5678
if loc_method == "เลือก จังหวัด / อำเภอ":
    prov = st.sidebar.selectbox("เลือกจังหวัด", list(PROVINCE_COORDS.keys()))
    dist = st.sidebar.selectbox("เลือกอำเภอ", list(PROVINCE_COORDS[prov]["districts"].keys()))
    selected_lat, selected_lon = PROVINCE_COORDS[prov]["districts"][dist]
elif loc_method == "กรอกพิกัด Lat/Long":
    selected_lat = st.sidebar.number_input("Latitude", value=15.1234, format="%.4f")
    selected_lon = st.sidebar.number_input("Longitude", value=102.5678, format="%.4f")

st.sidebar.header("3. ค่าตรวจวัดดินจากเซนเซอร์")
use_sensor = st.sidebar.checkbox("ใช้งานเซนเซอร์ NPK/pH/EC", value=True)
if use_sensor:
    ph_input = st.sidebar.number_input("ค่า pH ดิน", 3.0, 9.0, 5.5, 0.1)
    ec_input = st.sidebar.number_input("ค่า EC (mS/cm)", 0.0, 10.0, 0.5, 0.1)
    n_input = st.sidebar.number_input("ค่า N (mg/kg)", 0, 500, 25)
    p_input = st.sidebar.number_input("ค่า P (mg/kg)", 0, 500, 10)
    k_input = st.sidebar.number_input("ค่า K (mg/kg)", 0, 500, 35)
else:
    ph_input, ec_input, n_input, p_input, k_input = 5.5, 0.5, 25, 10, 35

# --- TAB CONTROL ---
tab1, tab2 = st.tabs(["🌾 ประมวลผลคำแนะนำเฉพาะแปลง", "📜 ประวัติการตรวจวัดดินย้อนหลัง"])

with tab1:
    st.subheader("📍 ตำแหน่งแปลงปลูกบนแผนที่ดาวเทียม")
    m = folium.Map(location=[selected_lat, selected_lon], zoom_start=12)
    folium.TileLayer('https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', attr='Google Satellite', name='ภาพดาวเทียม').add_to(m)
    folium.Marker([selected_lat, selected_lon], popup="แปลงปลูก", icon=folium.Icon(color="green")).add_to(m)
    map_data = st_folium(m, width=800, height=350)

    if loc_method == "ปักหมุดบนแผนที่" and map_data and map_data.get("last_clicked"):
        selected_lat = map_data["last_clicked"]["lat"]
        selected_lon = map_data["last_clicked"]["lng"]

    if st.button("ประมวลผลคำแนะนำและบันทึกประวัติ"):
        st.session_state['processed'] = True
        saved = save_analysis_history(crop_type, area_rai, selected_lat, selected_lon, ph_input, ec_input, n_input, p_input, k_input)
        if saved:
            st.toast("✅ บันทึกประวัติลงฐานข้อมูลเรียบร้อยแล้ว!", icon="💾")

    if st.session_state.get('processed'):
        st.markdown("---")
        soil_data = get_soil_series_from_postgis(selected_lat, selected_lon)
        
        st.subheader(f"📋 แผนการจัดการและขั้นตอนการใส่ปุ๋ยสำหรับ: {crop_type} ({area_rai} ไร่)")
        st.info(f"📍 **พิกัดแปลง:** {selected_lat:.4f}, {selected_lon:.4f} | **ชุดดิน (PostGIS DB):** {soil_data['name']} ({soil_data['texture']})")

        st.write("### 📊 1. ผลประเมินสภาพดินเฉพาะแปลง")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("pH (กรด-ด่าง)", ph_input)
        c2.metric("EC (ความเค็ม)", f"{ec_input} mS/cm")
        c3.metric("N (ไนโตรเจน)", f"{n_input} mg/kg")
        c4.metric("P (ฟอสฟอรัส)", f"{p_input} mg/kg")
        c5.metric("K (โพแทสเซียม)", f"{k_input} mg/kg")

        st.write("### 🧪 2. ขั้นตอนและวิธีการใส่ปุ๋ยแต่ละระยะ")
        if crop_type == "มันสำปะหลัง":
            st.table([
                {"ระยะเติบโต": "ระยะที่ 1: เตรียมดิน (ก่อนปลูก)", "สูตรปุ๋ย & อัตรา": "ปุ๋ยคอก/หมัก 500-1,000 กก./ไร่ + 15-15-15 อัตรา 25 กก./ไร่", "วิธีการใส่ปุ๋ยอย่างถูกต้อง": "หว่านปุ๋ยคอกทั่วแปลงแล้วไถกลบ หรือโรยรองก้นร่องก่อนกลบดินปลูกท่อนพันธุ์", "การใช้จุลินทรีย์เสริม": "ผสมจุลินทรีย์สังเคราะห์แสงกับปุ๋ยคอกก่อนไถกลบ 7 วัน"},
                {"ระยะเติบโต": "ระยะที่ 2: ตั้งตัว-สร้างลำต้น (2-3 เดือน)", "สูตรปุ๋ย & อัตรา": "46-0-0 (15 กก.) + 0-0-60 (10 กก./ไร่)", "วิธีการใส่ปุ๋ยอย่างถูกต้อง": "โรยปุ๋ยข้างแถวห่างจากโคนต้น 15-20 ซม. แล้วพูนโคนกลบดินทันทีกันปุ๋ยระเหย", "การใช้จุลินทรีย์เสริม": "ฉีดพ่นน้ำหมักชีวภาพ/EM ทางใบช่วงเช้าแดดอ่อนๆ ทุก 10-15 วัน"},
                {"ระยะเติบโต": "ระยะที่ 3: ระเบิดหัว-สะสมแป้ง (4-5 เดือน)", "สูตรปุ๋ย & อัตรา": "0-0-60 อัตรา 15 กก./ไร่", "วิธีการใส่ปุ๋ยอย่างถูกต้อง": "ใส่ขณะดินมีความชื้น ฝังกลบปุ๋ยในร่องระหว่างแถว", "การใช้จุลินทรีย์เสริม": "รดจุลินทรีย์ละลายโพแทสเซียมลงดินเพื่อช่วยย่อยสลาย K"}
            ])
        else:
            st.table([
                {"ระยะเติบโต": "ระยะที่ 1: รองพื้น/เตรียมแปลง", "สูตรปุ๋ย & อัตรา": "16-16-8 หรือ 18-12-6 (20-25 กก./ไร่)", "วิธีการใส่ปุ๋ยอย่างถูกต้อง": "หว่านทั่วแปลงก่อนคราด/ทำเทือก 1 วัน ให้ปุ๋ยผสมกับดินชั้นบน", "การใช้จุลินทรีย์เสริม": "หว่านปุ๋ยคอกหมักไตรโคเดอร์มา ป้องกันโรครากเน่า"},
                {"ระยะเติบโต": "ระยะที่ 2: แตกกอ/สร้างลำต้น", "สูตรปุ๋ย & อัตรา": "46-0-0 อัตรา 15-20 กก./ไร่", "วิธีการใส่ปุ๋ยอย่างถูกต้อง": "ระบายน้ำออกให้เหลือน้ำขังเล็กน้อย (5 ซม.) แล้วหว่านปุ๋ยให้ทั่ว", "การใช้จุลินทรีย์เสริม": "ฉีดพ่นจุลินทรีย์สังเคราะห์แสงช่วงเย็น"}
            ])

        st.write("### 📄 3. ดาวน์โหลดรายงานสรุป")
        pdf_bytes = generate_pdf_report(crop_type, area_rai, selected_lat, selected_lon, soil_data, ph_input, ec_input, n_input, p_input, k_input)
        st.download_button(
            label="📥 กดดาวน์โหลดไฟล์ PDF Report ทันที",
            data=pdf_bytes,
            file_name=f"Soil_Report_{selected_lat:.2f}_{selected_lon:.2f}.pdf",
            mime="application/pdf"
        )

with tab2:
    st.subheader("📜 ประวัติการประมวลผลและการตรวจวัดดินย้อนหลัง")
    history_data = load_analysis_history()
    
    if history_data:
        history_list = []
        for row in history_data:
            history_list.append({
                "วันที่-เวลา": row[0].strftime("%Y-%m-%d %H:%M"),
                "ชนิดพืช": row[1],
                "พื้นที่ (ไร่)": row[2],
                "พิกัด (Lat, Lon)": f"{row[3]:.4f}, {row[4]:.4f}",
                "pH": row[5],
                "EC (mS/cm)": row[6],
                "N (mg/kg)": row[7],
                "P (mg/kg)": row[8],
                "K (mg/kg)": row[9]
            })
        st.table(history_list)
    else:
        st.info("ยังไม่มีข้อมูลประวัติในระบบ หรือยังไม่ได้เชื่อมต่อกับฐานข้อมูล PostgreSQL")