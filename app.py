"""
Student Management System - Flask backend

This wraps the original CLI logic in a Flask
web server so the HTML frontend can call it over HTTP instead of using
input()/print().
"""

from flask import Flask, request, jsonify, session, send_from_directory
import mysql.connector as conn
import os
import pyqrcode
import io
import base64
import ast
import json
from datetime import datetime

try:
    from pyzbar.pyzbar import decode
    import cv2
    import numpy as np
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("SMS_SECRET_KEY", "dev-secret-change-me")

# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------
DB_CONFIG = dict(
    host=os.environ.get("SMS_DB_HOST", "localhost"),
    user=os.environ.get("SMS_DB_USER", "root"),
    password=os.environ.get("SMS_DB_PASSWORD", "rohit@76544"),
    database=os.environ.get("SMS_DB_NAME", "Student_Management_System"),
)


def get_db():
    """Open a fresh connection per request."""
    return conn.connect(**DB_CONFIG)


STUDENT_FIELDS = ["Name", "Age", "Gender", "Email", "Phone", "Department", "Semester", "Address"]
SUBJECT_MAP = {
    "Physics": "Physics",
    "Chemistry": "Chemistry",
    "Math": "Math",
    "Python": "Python",
    "General_Knowledge": "Genralknowledge",
    "General Knowledge": "Genralknowledge",
    "Genralknowledge": "Genralknowledge",
}


def require_role(role):
    return session.get("role") == role


# ---------------------------------------------------------------------------
# Serve the frontend
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory("templates", "index.html")


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(force=True)
    role = data.get("role")
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()

    if not role or not username or not password:
        return jsonify(success=False, message="Username and Password are required"), 400

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        if role == "Teacher":
            cur.execute(
                "SELECT * FROM teacher_info WHERE username = %s AND password = %s",
                (username, password),
            )
            result = cur.fetchone()
            if result:
                session["role"] = role
                session["user_id"] = username
                return jsonify(success=True, message="Login Successful...", role=role)

        elif role == "Student":
            cur.execute(
                "SELECT * FROM student_info WHERE (Student_ID = %s OR username = %s) AND password = %s",
                (username, username, password),
            )
            result = cur.fetchone()
            if result:
                session["role"] = role
                user_id = str(result.get("Student_ID") or result.get("username") or username)
                session["user_id"] = user_id
                return jsonify(success=True, message="Login Successful...", role=role)

        else:
            return jsonify(success=False, message="Invalid role"), 400

        return jsonify(success=False, message="Invalid Username or Password"), 401
    except Exception as e:
        return jsonify(success=False, message=f"Database error: {str(e)}"), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(success=True)


# ---------------------------------------------------------------------------
def qr_scanner():
    data = ""
    if not CV2_AVAILABLE:
        print("OpenCV or PyZBar is not available.")
        return data

    try:
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("Cannot open camera")
            return data

        barcode_detected = False
        while True:
            success, frame = cap.read()
            if not success:
                break

            for code in decode(frame):
                data = code.data.decode("utf8")
                points = code.polygon

                if points:
                    pts = np.array([(p.x, p.y) for p in points], np.int32)
                    pts = pts.reshape((-1, 1, 2))
                    cv2.polylines(frame, [pts], True, (0, 255, 0), 2)

                print(f"Detected Code : {data}")
                barcode_detected = True
                break

            cv2.imshow("Barcode/QRCode Scanner", frame)

            if barcode_detected or (cv2.waitKey(1) & 0xFF == ord("q")):
                break

        cap.release()
        cv2.destroyAllWindows()
    except Exception as e:
        print(f"QR Scanner exception: {e}")

    if data:
        with open("qr_info.txt", "w", encoding="utf-8") as f:
            f.write(data)

    return data


# ---------------------------------------------------------------------------
# Teacher actions
# ---------------------------------------------------------------------------
@app.route("/api/add_student", methods=["POST"])
def add_student():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    values = tuple(
        data.get(f, "")
        for f in ["Name", "Age", "Gender", "Email", "Phone", "Department", "Semester", "Address"]
    )

    db = get_db()
    cur = db.cursor()
    try:
        sql = (
            "insert into Add_Student(Name, Age, Gender, Email, Phone, Department, "
            "Semester, Address) values(%s, %s, %s, %s, %s, %s, %s, %s)"
        )
        cur.execute(sql, values)
        db.commit()
        return jsonify(success=True, message=f"{cur.rowcount} Student Added...")
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/search_student", methods=["GET"])
def search_student():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    student_id = request.args.get("student_id", "")

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM Add_Student WHERE Student_ID = %s", (student_id,))
        result = cur.fetchone()
        if not result:
            return jsonify(success=False, message="Student not found..."), 404
        return jsonify(success=True, student=result)
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/update_student", methods=["POST"])
def update_student():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    student_id = data.get("student_id", "")
    field = data.get("field", "")
    value = data.get("value", "")

    if field not in STUDENT_FIELDS:
        return jsonify(success=False, message="Invalid column name!"), 400

    db = get_db()
    cur = db.cursor()
    try:
        query = f"UPDATE Add_Student SET {field} = %s WHERE Student_ID = %s"
        cur.execute(query, (value, student_id))
        db.commit()
        return jsonify(success=True, message="Student updated successfully...")
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/delete_student", methods=["POST"])
def delete_student():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    student_id = data.get("student_id", "")

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute("DELETE FROM Add_Student WHERE Student_ID = %s", (student_id,))
        db.commit()
        return jsonify(success=True, message="Student Data Deleted successfully...")
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/update_marks", methods=["POST"])
def update_marks():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    student_id = data.get("student_id", "")
    raw_subject = data.get("subject", "")
    marks_val = data.get("marks", "")

    try:
        marks_num = int(marks_val)
    except (ValueError, TypeError):
        return jsonify(success=False, message="Invalid marks format! Must be an integer."), 400

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute("SELECT * FROM Marks WHERE Student_ID = %s", (student_id,))
        result = cur.fetchone()
        if not result:
            return jsonify(success=False, message="Student not found in Marks table..."), 404

        if raw_subject not in SUBJECT_MAP:
            return jsonify(success=False, message="Invalid subject name!"), 400

        subject_col = SUBJECT_MAP[raw_subject]

        query = f"UPDATE Marks SET {subject_col} = %s WHERE Student_ID = %s"
        cur.execute(query, (marks_num, student_id))
        db.commit()
        return jsonify(success=True, message="Marks Updated!")
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/notice", methods=["POST"])
def present_notice():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    notice = data.get("notice", "")
    with open("notice.txt", "w", encoding="utf-8") as f:
        f.write(notice)
    return jsonify(success=True, message="Notice Published!")


@app.route("/api/timetable", methods=["POST"])
def add_timetable():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403
    data = request.get_json(force=True)
    date = data.get("date", "")
    periods = data.get("periods", [])  # list of {subject, time}

    content = f"\nDate: {date}\n"
    for i, p in enumerate(periods, start=1):
        content += f"Period {i}: {p.get('subject', '')} [{p.get('time', '')}]\n"

    with open("timetable.txt", "w", encoding="utf-8") as f:
        f.write(content)
    return jsonify(success=True, message="Timetable Added Successfully...")


# ---------------------------------------------------------------------------
@app.route("/api/Attendence", methods=["POST", "GET"])
@app.route("/api/attendance", methods=["POST", "GET"])
def Attendence():
    if not require_role("Teacher"):
        return jsonify(success=False, message="Not logged in as Teacher"), 403

    qr_data = ""
    try:
        qr_data = qr_scanner()
    except Exception as e:
        print(f"Error invoking scanner: {e}")

    if not qr_data and os.path.exists("qr_info.txt"):
        try:
            with open("qr_info.txt", "r", encoding="utf-8") as f:
                qr_data = f.read().strip()
        except Exception:
            pass

    if not qr_data:
        return jsonify(success=False, message="No QR code scanned or camera window closed."), 400

    student_id = None
    date_str = datetime.now().strftime("%Y-%m-%d")

    try:
        parsed = ast.literal_eval(qr_data)
        if isinstance(parsed, (list, tuple)) and len(parsed) >= 1:
            student_id = str(parsed[0])
            if len(parsed) >= 2:
                date_str = str(parsed[1])
    except Exception:
        if "," in qr_data:
            parts = qr_data.split(",")
            student_id = parts[0].strip("['\" ]")
            if len(parts) > 1:
                date_str = parts[1].strip("['\" ]")
        else:
            student_id = qr_data.strip("['\" ]")

    if not student_id:
        return jsonify(success=False, message="Invalid QR code content"), 400

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS attendence (
                Student_ID VARCHAR(50),
                Date DATE,
                PRIMARY KEY (Student_ID, Date)
            )
        """)
        sql = "INSERT INTO attendence (Student_ID, Date) VALUES (%s, %s)"
        cur.execute(sql, (student_id, date_str))
        db.commit()
        return jsonify(success=True, message=f"Attendance recorded for Student ID: {student_id} on {date_str}")
    except conn.Error as e:
        if "1062" in str(e) or "Duplicate entry" in str(e):
            return jsonify(success=True, message=f"Attendance for Student ID {student_id} already recorded for {date_str}.")
        return jsonify(success=False, message=f"Database error: {str(e)}"), 500
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


# ---------------------------------------------------------------------------
# Student actions
# ---------------------------------------------------------------------------
@app.route("/api/personal_details", methods=["GET"])
def personal_details():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403
    student_id = session.get("user_id")

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM Add_Student WHERE Student_ID = %s", (student_id,))
        result = cur.fetchone()
        if not result:
            return jsonify(success=False, message="Student details not found..."), 404
        return jsonify(success=True, student=result)
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/marks", methods=["GET"])
def view_marks():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403
    student_id = session.get("user_id")

    db = get_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM Marks WHERE Student_ID = %s", (student_id,))
        result = cur.fetchone()
        if not result:
            return jsonify(success=False, message="Student marks not found..."), 404

        phys = result.get("Physics") or result.get("physics") or 0
        chem = result.get("Chemistry") or result.get("chemistry") or 0
        math = result.get("Math") or result.get("math") or 0
        pyth = result.get("Python") or result.get("python") or 0
        gk = (
            result.get("Genralknowledge")
            or result.get("General_Knowledge")
            or result.get("General Knowledge")
            or 0
        )

        total = phys + chem + math + pyth + gk
        marks = {
            "Physics": phys,
            "Chemistry": chem,
            "Math": math,
            "Python": pyth,
            "General Knowledge": gk,
            "Total": total,
            "Percentage": round(total / 5.0, 2),
        }
        return jsonify(success=True, marks=marks)
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/notice", methods=["GET"])
def read_notice():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403
    try:
        with open("notice.txt", "r", encoding="utf-8", errors="replace") as f:
            return jsonify(success=True, notice=f.read())
    except FileNotFoundError:
        return jsonify(success=True, notice="No notice posted yet.")


@app.route("/api/change_password", methods=["POST"])
def change_password():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403
    data = request.get_json(force=True)
    student_id = session.get("user_id")
    old_pass = data.get("old_password", "").strip()
    new_pass = data.get("new_password", "").strip()

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            "SELECT * FROM student_info WHERE Student_ID = %s AND password = %s",
            (student_id, old_pass),
        )
        result = cur.fetchone()
        if not result:
            return jsonify(success=False, message="Wrong Password..."), 401

        cur.execute(
            "UPDATE student_info SET password = %s WHERE Student_ID = %s",
            (new_pass, student_id),
        )
        db.commit()
        return jsonify(success=True, message="Password Changed Successfully...")
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        cur.close()
        db.close()


@app.route("/api/timetable", methods=["GET"])
def read_timetable():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403
    try:
        with open("timetable.txt", "r", encoding="utf-8", errors="replace") as f:
            return jsonify(success=True, timetable=f.read())
    except FileNotFoundError:
        return jsonify(success=True, timetable="No timetable added yet.")


# ---------------------------------------------------------------------------
@app.route("/api/Proxy", methods=["GET"])
@app.route("/api/proxy", methods=["GET"])
def Proxy():
    if not require_role("Student"):
        return jsonify(success=False, message="Not logged in as Student"), 403

    student_db_id = session.get("user_id")
    if not student_db_id:
        return jsonify(success=False, message="Student ID not found in session"), 400

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    data = [str(student_db_id), date_str]

    try:
        qr = pyqrcode.create(str(data))
        buffer = io.BytesIO()
        qr.png(buffer, scale=8)
        qr_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        return jsonify(
            success=True,
            message="QR Code created successfully...",
            student_id=student_db_id,
            date=date_str,
            qr_code=f"data:image/png;base64,{qr_b64}",
        )
    except Exception as e:
        return jsonify(success=False, message=f"Failed to create QR Code: {str(e)}"), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)

