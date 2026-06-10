import pandas as pd
from django.contrib.auth.models import User
from core.models import Profile, Subject, Attendance


def import_students(file_path, semester, branch):
    # 🔥 Read full Excel (no header)
    df = pd.read_excel(file_path, header=None)

    # 🔥 Extract subject rows
    subject_names = df.iloc[6]
    subject_codes = df.iloc[7]

    # 🔥 Student data starts from row 10
    df = df.iloc[10:]
    df.reset_index(drop=True, inplace=True)

    print("Subjects detected:", list(subject_names))

    for i, row in df.iterrows():
        try:
            reg_value = row.iloc[1]

            # ❌ Skip empty rows
            if pd.isna(reg_value):
                continue

            # ✅ Registration number (DO NOT CHANGE)
            reg = str(int(reg_value))

            # ✅ Name from Excel
            name = str(row.iloc[2]).strip()

            # ❌ Skip invalid names
            if name.lower() in ["nan", "", "none"]:
                name = reg   # fallback (safe)

            # ✅ Split name properly
            name_parts = name.split()
            first_name = name_parts[0]
            last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

            # ✅ Create or update user
            user, created = User.objects.get_or_create(username=reg)

            # 🔥 ALWAYS UPDATE NAME (important)
            user.first_name = first_name
            user.last_name = last_name
            user.set_password(reg)
            user.save()

            # ✅ Create profile (only once)
            Profile.objects.get_or_create(
                user=user,
                defaults={
                    "role": "student",
                    "branch": branch,
                    "semester": semester
                }
            )

            # 🔥 STORE ATTENDANCE
            for col_index in range(3, len(row)):
                value = row.iloc[col_index]

                if pd.isna(value):
                    continue

                subject_code = str(subject_codes[col_index]).strip()
                subject_name = str(subject_names[col_index]).strip()

                # ❌ Skip garbage columns
                if subject_name.lower() in ["nan", "", "none"]:
                    continue

                if not subject_code[:2].isalpha():
                    continue

                # ✅ Create subject
                subject, _ = Subject.objects.get_or_create(
                    name=subject_name,
                    defaults={
                        "code": subject_code,
                        "semester": semester,
                        "branch": branch
                    }
                )

                # ✅ Save attendance
                Attendance.objects.update_or_create(
                    student=user,
                    subject=subject,
                    defaults={"percentage": float(value)}
                )

            print(f"✔ Imported: {reg} - {first_name} {last_name}")

        except Exception as e:
            print(f"❌ Row {i}: {e}")

    print("✅ IMPORT DONE")