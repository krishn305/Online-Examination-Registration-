from django.urls import path
from . import views

urlpatterns = [

    # 🔐 AUTH
    path('', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # 🎓 STUDENT
    path('dashboard/', views.dashboard, name='dashboard'),
    path('register_exam/', views.register_exam, name='register_exam'),
    path('admit_card.pdf', views.admit_card, name='admit_card'),

    # 🎫 HELPDESK (STUDENT)
    path('raise-ticket/', views.raise_ticket, name='raise_ticket'),

    # 🏥 MEDICAL LEAVE (STUDENT)
    path('upload-medical/', views.upload_medical, name='upload_medical'),

    # 🔔 NOTIFICATIONS
    path('mark-notification-read/', views.mark_notification_read, name='mark_notification_read'),

    # 👑 ADMIN
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('generate-seating/', views.generate_seating, name='generate_seating'),
    path('export-revenue-pdf/', views.export_revenue_pdf, name='export_revenue_pdf'),
    path('archive-semester/', views.archive_semester, name='archive_semester'),

    # 👑 ADMIN — Release Control & Verification
    path('approve-all/', views.approve_all_students, name='approve_all'),
    path('approve-student/<int:reg_id>/', views.approve_single_student, name='approve_single'),
    path('reject-admin/<int:reg_id>/', views.admin_reject_student, name='admin_reject'),
    path('toggle-download/', views.toggle_download, name='toggle_download'),
    path('update-release-date/', views.update_release_date, name='update_release_date'),
    path('upload-admin-signature/', views.upload_admin_signature, name='upload_admin_signature'),

    # 👑 ADMIN — Exam Schedule Management
    path('manage-schedule/', views.manage_exam_schedule, name='manage_schedule'),
    path('delete-schedule/<int:schedule_id>/', views.delete_exam_schedule, name='delete_schedule'),

    # 👨‍🏫 ADVISOR
    path('advisor-dashboard/', views.advisor_dashboard, name='advisor_dashboard'),
    path('resolve-ticket/<int:ticket_id>/', views.resolve_ticket, name='resolve_ticket'),
    path('approve-medical/<int:leave_id>/<str:action>/', views.approve_medical, name='approve_medical'),
    path('send-all-warnings/', views.send_all_warnings, name='send_all_warnings'),
    path('student-attendance-data/<int:user_id>/', views.student_attendance_data, name='student_attendance_data'),

    # 👨‍🏫 ADVISOR — Verification
    path('verify-student/<int:reg_id>/', views.verify_student, name='verify_student'),
    path('reject-student/<int:reg_id>/', views.reject_student, name='reject_student'),

    # 🔍 QR VERIFICATION (Public)
    path('verify/<str:qr_hash>/', views.verify_qr, name='verify_qr'),

    # 💳 PAYMENT
    path('create_payment/', views.create_payment, name='create_payment'),

    # 📊 ATTENDANCE
    path('update-attendance/', views.update_attendance, name='update_attendance'),

    # 📁 EXCEL
    path('upload-excel/', views.upload_excel, name='upload_excel'),
    path('download-sample/', views.download_sample, name='download_sample'),

    # 👨‍🎓 STUDENT MANAGEMENT
    path('add-student/', views.add_student, name='add_student'),
    path('delete-student/<int:user_id>/', views.delete_student, name='delete_student'),

    # 📲 WHATSAPP
    path('send-warning/<str:regno>/<str:subject>/', views.send_warning, name='send_warning'),
]